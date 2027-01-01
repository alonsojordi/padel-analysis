"""Local web server for the v1 (ADR 0005): list of matches, report, new match and calibration.

Uses only the Python standard library: no new dependency, no network beyond ``127.0.0.1``.
Only the report, its heat maps and clips and the calibration images are served; positions, audio
and the rest of the match folder never are. Player names only travel in request bodies, never in
a URL, and nothing here logs requests.

Writing requests (POST) need the ``X-Padel`` header: a page of another site cannot add it
without the browser asking first, and this server does not allow that. The page never sends
file paths: videos are referred to by a random token that the server handed out.
"""

from __future__ import annotations

import contextlib
import json
import mimetypes
import re
import secrets
import subprocess  # file picker, run with a fixed script
import sys
import threading
import time
from dataclasses import dataclass
from html import escape
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from padel import pipeline
from padel.config import Settings
from padel.core.match import MATCH_FILE, VIDEO_SUFFIXES, list_videos, load_match
from padel.court.calibration import CALIBRATION_FILE, OVERLAY_FILE
from padel.players import who
from padel.players.anchors import ANCHOR_DIR
from padel.players.identity import PLAYER_IDS
from padel.players.track_stage import load_tracks
from padel.points import review as rv
from padel.points.segment import POINTS_FILE
from padel.report.html import HEATMAP_DIR, NAMES_FILE, REPORT_FILE, load_names
from padel.report.won_lost import PAGE_FILE as WON_LOST_PAGE
from padel.video.clips import CLIPS_DIR
from padel.video.review_clip import REVIEW_CLIPS_DIR
from padel.web import actions, pages
from padel.web.jobs import Jobs
from padel.web.queue import ProcessingQueue, QueueError, subprocess_launcher

HOST = "127.0.0.1"
DEFAULT_PORT = 8000
_PUBLIC_DIRS = (HEATMAP_DIR, CLIPS_DIR, ANCHOR_DIR, REVIEW_CLIPS_DIR)
_PUBLIC_FILES = (REPORT_FILE, OVERLAY_FILE, actions.FRAME_FILE, WON_LOST_PAGE)
_RANGE = re.compile(r"^bytes=(\d*)-(\d*)$")
MAX_BODY = 64 * 1024
TOKEN_TTL_S = 30 * 60  # a video token stops working after this
CHUNK = 256 * 1024  # files are sent in pieces of this size, never whole in memory
PICKER_TIMEOUT_S = 600
_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
    "img-src 'self' data:; media-src 'self'; connect-src 'self'; base-uri 'none'; "
    "form-action 'none'"
)
_PICKER_SCRIPT = (
    "import sys, tkinter as tk\n"
    "from tkinter import filedialog\n"
    "sys.stdout.reconfigure(encoding='utf-8')\n"
    "r = tk.Tk(); r.withdraw(); r.attributes('-topmost', True)\n"
    "print(filedialog.askopenfilename(title='Elige el vídeo del partido', filetypes=["
    "('Vídeos', '*.mov *.mp4 *.m4v *.mkv *.avi'), ('Todos', '*.*')]))\n"
)


@dataclass(frozen=True)
class MatchEntry:
    name: str
    ready: bool  # has a report to look at
    calibrated: bool = False
    has_points: bool = False


def list_matches(work_dir: Path) -> list[MatchEntry]:
    """Folders of ``work_dir`` that hold a match or a joined report, newest names first.

    Folders that are not matches (hidden, starting with ``_``, odd names) are left out.
    """
    if not work_dir.is_dir():
        return []
    entries = []
    for d in work_dir.iterdir():
        if not d.is_dir() or d.name.startswith((".", "_")) or not actions.NAME_RE.match(d.name):
            continue
        has_report = (d / REPORT_FILE).is_file()
        if has_report or (d / MATCH_FILE).is_file():
            entries.append(
                MatchEntry(
                    d.name,
                    has_report,
                    (d / CALIBRATION_FILE).is_file(),
                    (d / POINTS_FILE).is_file(),
                )
            )
    return sorted(entries, key=lambda e: e.name, reverse=True)


def _item(e: MatchEntry) -> str:
    name = escape(e.name, quote=True)
    if e.ready:
        right = (
            f'<a href="/m/{name}/">Ver informe</a> <a href="/revisar/{name}">Revisar puntos</a> '
            f'<button class="sec" data-act="repetir-quien" data-match="{name}">'
            "Repetir quién es quién</button> "
            f'<button class="sec" data-act="bola" data-match="{name}" '
            'title="Tarda unas 5 h en un partido de 90 min. Mejor tras revisar los puntos.">'
            "Seguir la bola</button>"
        )
    elif e.calibrated:
        right = (
            '<span class="estado">Calibrado</span> '
            f'<button data-act="encolar" data-match="{name}">Procesar</button> '
            f'<a href="/calibrar/{name}?repetir=1">repetir calibración</a>'
        )
        if e.has_points:
            right += f' <a href="/revisar/{name}">Revisar puntos</a>'
    else:
        right = (
            f'<span class="estado">Falta calibrar</span> <a href="/calibrar/{name}">Calibrar</a>'
        )
    return (
        f'<li data-match="{name}" data-ready="{int(e.ready)}">'
        f'<span>{escape(e.name)}</span><span class="st">{right}</span></li>'
    )


def render_index(entries: list[MatchEntry]) -> str:
    if entries:
        body = "<ul>" + "".join(_item(e) for e in entries) + "</ul>"
    else:
        body = '<p>Todavía no hay partidos. Pulsa "Nuevo partido" para añadir el primero.</p>'
    return pages.index_page(body)


def _number(body: dict[str, Any], key: str) -> float | None:
    value = body.get(key)
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def resolve_public_file(work_dir: Path, name: str, rel: str) -> Path | None:
    """Map ``/m/<name>/<rel>`` to a file, only if it is the report, an image or a clip."""
    if not name or name.startswith(".") or "/" in name or "\\" in name:
        return None
    rel = rel or REPORT_FILE
    parts = rel.split("/")
    if any(p in ("", ".", "..") or "\\" in p or ":" in p for p in parts):
        return None
    if rel not in _PUBLIC_FILES and not (len(parts) == 2 and parts[0] in _PUBLIC_DIRS):
        return None
    root = work_dir.resolve()
    path = (root / name / rel).resolve()
    if root not in path.parents or not path.is_file():
        return None
    return path


def parse_range(header: str, size: int) -> tuple[int, int] | None:
    """Return inclusive (start, end) of a single byte range, or ``None`` if not satisfiable."""
    m = _RANGE.match(header.strip())
    if not m or (not m.group(1) and not m.group(2)) or size <= 0:
        return None
    if not m.group(1):  # suffix: last N bytes
        n = int(m.group(2))
        return (max(size - n, 0), size - 1) if n > 0 else None
    start = int(m.group(1))
    end = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
    return (start, end) if start <= end and start < size else None


class WebApp:
    """State shared by the requests: settings, background jobs and the videos on offer."""

    def __init__(self, settings: Settings, queue: ProcessingQueue | None = None) -> None:
        self.settings = settings
        self.jobs = Jobs()
        self.queue = queue or ProcessingQueue(
            settings.paths.work_dir, subprocess_launcher(settings)
        )
        self._videos: dict[str, tuple[Path, float]] = {}
        self._review_lock = threading.Lock()

    def offer(self, path: Path) -> dict[str, str]:
        """Hand out a random, short-lived token for a video: the page never sends paths."""
        now = time.monotonic()
        self._videos = {t: v for t, v in self._videos.items() if v[1] > now}
        token = secrets.token_hex(8)
        self._videos[token] = (path, now + TOKEN_TTL_S)
        return {"token": token, "name": path.name}

    def video_for(self, token: object) -> Path | None:
        entry = self._videos.get(str(token))
        if entry is None or entry[1] <= time.monotonic():
            return None
        return entry[0]

    def enqueue(self, name: str) -> dict[str, object]:
        try:
            pipeline.check_ready_to_process(self.settings, name)
            self.queue.enqueue(name)
        except (pipeline.PipelineError, QueueError) as exc:
            return {"error": str(exc)}
        return {"ok": True}

    def enqueue_ball(self, name: str) -> dict[str, object]:
        try:
            pipeline.check_ball_ready(self.settings, name)
            self.queue.enqueue(name, "ball")
        except (pipeline.PipelineError, QueueError) as exc:
            return {"error": str(exc)}
        return {"ok": True}

    # -- who is who (A2) --------------------------------------------------------------------
    def who_data(self, name: str) -> dict[str, object]:
        match_dir = self.settings.paths.work_dir / name
        if not match_dir.is_dir():
            return {"error": "No encuentro ese partido."}
        images = who.load_images(match_dir)
        names = load_names(match_dir)
        return {
            "images": [f"/m/{name}/{ANCHOR_DIR}/{i['file']}" for i in images],
            "names": {pid: names.get(pid, "") for pid in PLAYER_IDS},
            "min": who.MIN_CONFIRMED,
            "players": list(PLAYER_IDS),
        }

    def who_save(self, name: str, body: dict[str, Any]) -> dict[str, object]:
        match_dir = self.settings.paths.work_dir / name
        tracks = load_tracks(match_dir) if match_dir.is_dir() else None
        if tracks is None:
            return {"error": "Procesa antes el partido."}
        names = actions.clean_player_names(body.get("names"))
        if len(names) != len(PLAYER_IDS):
            return {"error": "Escribe el nombre de los 4 jugadores."}
        try:
            who.save_confirmation(match_dir, tracks, body.get("answers"))
        except who.WhoError as exc:
            return {"error": str(exc)}
        (match_dir / NAMES_FILE).write_text(json.dumps(names, ensure_ascii=False), encoding="utf-8")
        return self.enqueue(name)  # goes on with the identities, metrics, points and report

    def who_skip(self, name: str) -> dict[str, object]:
        match_dir = self.settings.paths.work_dir / name
        if not match_dir.is_dir():
            return {"error": "No encuentro ese partido."}
        who.skip(match_dir)
        return self.enqueue(name)

    def who_reset(self, name: str) -> dict[str, object]:
        match_dir = self.settings.paths.work_dir / name
        if not match_dir.is_dir():
            return {"error": "No encuentro ese partido."}
        if any(
            i["match"] == name and i["state"] in ("waiting", "running") for i in self.queue.status()
        ):
            return {"error": "Ese partido se está procesando. Cancélalo antes."}
        who.reset(match_dir)
        return self.enqueue(name)

    # -- review of points (A3) --------------------------------------------------------------
    def review_state(self, name: str, review: rv.Review | None = None) -> dict[str, object]:
        match_dir = self.settings.paths.work_dir / name
        info = load_match(match_dir) if match_dir.is_dir() else None
        review = review or (rv.load_review(match_dir) if info else None)
        if info is None or review is None:
            return {"error": "Este partido aún no tiene puntos detectados."}
        return {
            "duration": info.source.duration_s,
            "finished": review.finished,
            "doubt_below": rv.DOUBT_BELOW,
            "points": [p.model_dump() for p in rv.live_points(review)],
            "summary": rv.summary(review),
            "can_undo": bool(review.history),
        }

    def review_action(self, name: str, action: str, body: dict[str, Any]) -> dict[str, object]:
        match_dir = self.settings.paths.work_dir / name
        info = load_match(match_dir) if match_dir.is_dir() else None
        if info is None:
            return {"error": "No encuentro ese partido."}
        duration = info.source.duration_s
        raw_id = body.get("id")
        pid = raw_id if isinstance(raw_id, int) and not isinstance(raw_id, bool) else None
        t, start, end = _number(body, "t"), _number(body, "start"), _number(body, "end")
        fields = body.get("fields")
        with self._review_lock:
            review = rv.load_review(match_dir)
            if review is None:
                return {"error": "Este partido aún no tiene puntos detectados."}
            try:
                created: int | None = None
                if action == "cambiar" and pid is not None and isinstance(fields, dict):
                    rv.update_point(review, pid, fields, duration)
                elif action == "partir" and pid is not None and t is not None:
                    rv.split_point(review, pid, t, duration)
                elif action == "unir" and pid is not None:
                    rv.join_with_next(review, pid)
                elif action == "borrar" and pid is not None:
                    rv.delete_point(review, pid)
                elif action == "anadir" and start is not None and end is not None:
                    created = rv.add_point(review, start, end, duration)
                elif action == "deshacer":
                    rv.undo(review)
                elif action == "terminar":
                    rv.finish(match_dir, review)
                else:
                    return {"error": "Petición no válida."}
            except rv.ReviewError as exc:
                return {"error": str(exc)}
            rv.save_review(match_dir, review)
            state = self.review_state(name, review)
        if created is not None:
            state["created"] = created
        return state

    def start_review_clip(self, name: str, body: dict[str, Any]) -> dict[str, object]:
        start, end = body.get("start"), body.get("end")
        if not (isinstance(start, int | float) and isinstance(end, int | float)):
            return {"error": "Petición no válida."}
        settings = self.settings
        job = self.jobs.start(
            lambda: pipeline.cut_review_clip(settings, name, float(start), float(end)),
            (*actions.EXPECTED_ERRORS, actions.ActionError),
        )
        return {"job": job}

    def cancel(self, name: str) -> dict[str, object]:
        try:
            self.queue.cancel(name)
        except QueueError as exc:
            return {"error": str(exc)}
        return {"ok": True}

    def folder_videos(self) -> list[dict[str, str]]:
        videos_dir = self.settings.paths.videos_dir
        if not videos_dir.is_dir():
            return []
        return [self.offer(p) for p in list_videos(videos_dir)]

    def pick_video(self) -> dict[str, Any]:
        """Open the Windows file dialog (in its own process) and offer the chosen video."""
        try:
            done = subprocess.run(  # noqa: S603
                [sys.executable, "-c", _PICKER_SCRIPT],
                capture_output=True,
                timeout=PICKER_TIMEOUT_S,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return {"error": "No se ha podido abrir el selector. Elige un vídeo de la lista."}
        if done.returncode != 0:
            return {"error": "El selector no está disponible. Elige un vídeo de la lista."}
        chosen = done.stdout.decode("utf-8", "replace").strip()
        if not chosen:
            return {"error": "No se ha elegido ningún vídeo."}
        path = Path(chosen)
        if path.suffix.lower() not in VIDEO_SUFFIXES or not path.is_file():
            return {"error": "Ese archivo no parece un vídeo."}
        return self.offer(path)

    def start_import(self, body: dict[str, Any]) -> dict[str, Any]:
        source = self.video_for(body.get("video"))
        if source is None or not source.is_file():
            return {"error": "Elige primero un vídeo (la elección caduca a los 30 minutos)."}
        raw_name = body.get("name")
        name = str(raw_name) if isinstance(raw_name, str) and raw_name.strip() else None
        players = actions.clean_player_names(body.get("players"))
        work = self.settings.paths.work_dir
        chunk = self.settings.processing.chunk_seconds
        job = self.jobs.start(
            lambda: actions.import_video(
                source, work, name=name, players=players, chunk_seconds=chunk
            ),
            (*actions.EXPECTED_ERRORS, actions.ActionError),
        )
        return {"job": job}

    def start_prepare(self, name: str, body: dict[str, Any]) -> dict[str, Any]:
        work, videos = self.settings.paths.work_dir, self.settings.paths.videos_dir
        manual = body.get("manual") is True
        job = self.jobs.start(
            lambda: actions.prepare_calibration(work, videos, name, manual=manual),
            (*actions.EXPECTED_ERRORS, actions.ActionError),
        )
        return {"job": job}

    def start_save(self, name: str, body: dict[str, Any]) -> dict[str, Any]:
        work, videos = self.settings.paths.work_dir, self.settings.paths.videos_dir
        points = body.get("points")
        job = self.jobs.start(
            lambda: actions.save_clicks(work, videos, name, points),
            (*actions.EXPECTED_ERRORS, actions.ActionError),
        )
        return {"job": job}


def make_handler(app: WebApp, allowed_hosts: frozenset[str]) -> type[BaseHTTPRequestHandler]:
    work_dir = app.settings.paths.work_dir

    class Handler(BaseHTTPRequestHandler):
        server_version = "padel-web"

        def log_message(self, format: str, *args: Any) -> None:
            """No request log: paths could carry match names."""

        def _send_headers(
            self, status: HTTPStatus, ctype: str, length: int, extra: dict[str, str]
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(length))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", _CSP)
            self.send_header("Cache-Control", "no-store")
            for k, v in extra.items():
                self.send_header(k, v)
            self.end_headers()

        def _send(self, status: HTTPStatus, body: bytes, ctype: str, extra: dict[str, str]) -> None:
            self._send_headers(status, ctype, len(body), extra)
            if self.command != "HEAD":
                self.wfile.write(body)

        def _text(self, status: HTTPStatus, text: str) -> None:
            self._send(status, text.encode("utf-8"), "text/html; charset=utf-8", {})

        def _json(self, obj: dict[str, Any], status: HTTPStatus = HTTPStatus.OK) -> None:
            self._send(status, json.dumps(obj).encode("utf-8"), "application/json", {})

        def _host_ok(self) -> bool:
            return self.headers.get("Host", "") in allowed_hosts  # DNS rebinding protection

        def do_HEAD(self) -> None:
            self.do_GET()

        def do_GET(self) -> None:
            if not self._host_ok():
                self._text(HTTPStatus.FORBIDDEN, "No permitido.")
                return
            path = self.path.split("?", 1)[0].split("#", 1)[0]
            if "%" in path:
                self._text(HTTPStatus.NOT_FOUND, "No encontrado.")
                return
            if path == "/":
                self._text(HTTPStatus.OK, render_index(list_matches(work_dir)))
            elif path == "/guia":
                self._text(HTTPStatus.OK, pages.guide_page())
            elif path == "/nuevo":
                self._text(HTTPStatus.OK, pages.new_match_page())
            elif path.startswith("/calibrar/") and actions.NAME_RE.match(path[10:]):
                self._text(HTTPStatus.OK, pages.calibrate_page())
            elif path == "/api/videos":
                self._json({"videos": app.folder_videos()})
            elif path.startswith("/quien/") and actions.NAME_RE.match(path[7:]):
                self._text(HTTPStatus.OK, pages.who_page())
            elif path.startswith("/api/quien/") and actions.NAME_RE.match(path[11:]):
                self._json(app.who_data(path[11:]))
            elif path.startswith("/revisar/") and actions.NAME_RE.match(path[9:]):
                self._text(HTTPStatus.OK, pages.review_page())
            elif path.startswith("/api/revision/") and actions.NAME_RE.match(path[14:]):
                self._json(app.review_state(path[14:]))
            elif path == "/api/cola":
                self._json({"items": app.queue.status()})
            elif path.startswith("/api/trabajos/"):
                job = app.jobs.get(path[14:])
                if job is None:
                    self._json({"state": "error", "error": "Trabajo desconocido."})
                else:
                    self._json({"state": job.state, "result": job.result, "error": job.error})
            elif path.startswith("/m/"):
                self._get_match_file(path)
            else:
                self._text(HTTPStatus.NOT_FOUND, "No encontrado.")

        def _get_match_file(self, path: str) -> None:
            name, sep, rel = path[3:].partition("/")
            if not sep and name:
                self.send_response(HTTPStatus.MOVED_PERMANENTLY)
                self.send_header("Location", f"/m/{name}/")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            file = resolve_public_file(work_dir, name, rel)
            if file is None:
                self._text(HTTPStatus.NOT_FOUND, "No encontrado.")
            else:
                self._serve_file(file)

        def do_POST(self) -> None:
            origin = self.headers.get("Origin")
            if (
                not self._host_ok()
                or self.headers.get("X-Padel") != "1"
                or (origin is not None and origin != f"http://{self.headers.get('Host')}")
            ):
                self._json({"error": "No permitido."}, HTTPStatus.FORBIDDEN)
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = -1
            if not 0 <= length <= MAX_BODY:
                self._json({"error": "Petición no válida."}, HTTPStatus.BAD_REQUEST)
                return
            try:
                body = json.loads(self.rfile.read(length) or b"{}")
            except ValueError:
                body = None
            if not isinstance(body, dict):
                self._json({"error": "Petición no válida."}, HTTPStatus.BAD_REQUEST)
                return
            path = self.path.split("?", 1)[0]
            if path == "/api/elegir-video":
                self._json(app.pick_video())
            elif path == "/api/importar":
                self._json(app.start_import(body))
            elif m := re.fullmatch(r"/api/(calibrar|cola|quien|revision)/([^/]+)/(\w+)", path):
                kind, name, action = m.groups()
                if not actions.NAME_RE.match(name):
                    self._json({"error": "No encuentro ese partido."}, HTTPStatus.NOT_FOUND)
                elif (kind, action) == ("calibrar", "preparar"):
                    self._json(app.start_prepare(name, body))
                elif (kind, action) == ("calibrar", "guardar"):
                    self._json(app.start_save(name, body))
                elif (kind, action) == ("cola", "encolar"):
                    self._json(app.enqueue(name))
                elif (kind, action) == ("cola", "bola"):
                    self._json(app.enqueue_ball(name))
                elif (kind, action) == ("cola", "cancelar"):
                    self._json(app.cancel(name))
                elif kind == "revision" and action == "clip":
                    self._json(app.start_review_clip(name, body))
                elif kind == "revision" and action == "informe":
                    self._json(app.enqueue(name))
                elif kind == "revision":
                    self._json(app.review_action(name, action, body))
                elif (kind, action) == ("quien", "guardar"):
                    self._json(app.who_save(name, body))
                elif (kind, action) == ("quien", "omitir"):
                    self._json(app.who_skip(name))
                elif (kind, action) == ("quien", "repetir"):
                    self._json(app.who_reset(name))
                else:
                    self._json({"error": "No encontrado."}, HTTPStatus.NOT_FOUND)
            else:
                self._json({"error": "No encontrado."}, HTTPStatus.NOT_FOUND)

        def _serve_file(self, file: Path) -> None:
            size = file.stat().st_size
            ctype = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
            if ctype.startswith("text/"):
                ctype += "; charset=utf-8"
            rng = self.headers.get("Range")
            start, end, status = 0, size - 1, HTTPStatus.OK
            extra = {"Accept-Ranges": "bytes"}
            if rng:
                parsed = parse_range(rng, size)
                if parsed is None:
                    self._send(
                        HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE,
                        b"",
                        ctype,
                        {"Content-Range": f"bytes */{size}"},
                    )
                    return
                start, end = parsed
                status = HTTPStatus.PARTIAL_CONTENT
                extra["Content-Range"] = f"bytes {start}-{end}/{size}"
            self._send_headers(status, ctype, end - start + 1, extra)
            if self.command == "HEAD":
                return
            with file.open("rb") as fh, contextlib.suppress(ConnectionError):
                fh.seek(start)
                left = end - start + 1
                while left > 0:
                    piece = fh.read(min(CHUNK, left))
                    if not piece:
                        break
                    self.wfile.write(piece)
                    left -= len(piece)

    return Handler


def create_server(
    settings: Settings,
    port: int = DEFAULT_PORT,
    *,
    queue: ProcessingQueue | None = None,
    resume: bool = False,
) -> ThreadingHTTPServer:
    """Server bound to this computer only. ``port`` 0 picks a free one (tests).

    With ``resume`` the matches that were being processed when the server stopped go on.
    """
    server = ThreadingHTTPServer((HOST, port), BaseHTTPRequestHandler)
    real_port = server.server_address[1]
    hosts = frozenset({f"127.0.0.1:{real_port}", f"localhost:{real_port}"})
    app = WebApp(settings, queue)
    server.RequestHandlerClass = make_handler(app, hosts)
    if resume:
        app.queue.recover()
    return server
