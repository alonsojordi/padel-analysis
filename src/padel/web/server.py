"""Local web server for the v1 (ADR 0005), iteration (a): list of matches and their report.

Uses only the Python standard library: no new dependency, no network beyond ``127.0.0.1``.
Only the report, its heat maps and its clips are served; positions, audio and the rest of the
match folder are never exposed. Player names are never put in a URL.
"""

from __future__ import annotations

import mimetypes
import re
from dataclasses import dataclass
from html import escape
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from padel.core.match import MATCH_FILE
from padel.report.html import HEATMAP_DIR, REPORT_FILE
from padel.video.clips import CLIPS_DIR

HOST = "127.0.0.1"
DEFAULT_PORT = 8000
_PUBLIC_DIRS = (HEATMAP_DIR, CLIPS_DIR)
_RANGE = re.compile(r"^bytes=(\d*)-(\d*)$")
_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
    "img-src 'self' data:; media-src 'self'; base-uri 'none'; form-action 'none'"
)
_STYLE = """
body{font-family:system-ui,sans-serif;max-width:720px;margin:32px auto;padding:0 16px;color:#222}
h1{font-size:1.5rem}
ul{list-style:none;padding:0}
li{background:#fff;border:1px solid #ddd;border-radius:10px;padding:14px 16px;margin:10px 0;
display:flex;justify-content:space-between;align-items:center}
a{color:#0b5cad;text-decoration:none;font-weight:600}
.estado{color:#666;font-size:.9rem}
body{background:#f6f6f6}
"""


@dataclass(frozen=True)
class MatchEntry:
    name: str
    ready: bool  # has a report to look at


def list_matches(work_dir: Path) -> list[MatchEntry]:
    """Folders of ``work_dir`` that hold a match or a joined report, newest names first."""
    if not work_dir.is_dir():
        return []
    entries = []
    for d in work_dir.iterdir():
        if not d.is_dir() or d.name.startswith("."):
            continue
        has_report = (d / REPORT_FILE).is_file()
        if has_report or (d / MATCH_FILE).is_file():
            entries.append(MatchEntry(d.name, has_report))
    return sorted(entries, key=lambda e: e.name, reverse=True)


def render_index(entries: list[MatchEntry]) -> str:
    if entries:
        items = "".join(
            f"<li><span>{escape(e.name)}</span>"
            + (
                f'<a href="/m/{escape(e.name, quote=True)}/">Ver informe</a>'
                if e.ready
                else '<span class="estado">Sin informe todavía</span>'
            )
            + "</li>"
            for e in entries
        )
        body = f"<ul>{items}</ul>"
    else:
        body = "<p>Todavía no hay partidos. Importa uno con <code>padel ingest</code>.</p>"
    return (
        '<!doctype html><html lang="es"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>Mis partidos</title><style>{_STYLE}</style></head>"
        f"<body><h1>Mis partidos</h1>{body}</body></html>"
    )


def resolve_public_file(work_dir: Path, name: str, rel: str) -> Path | None:
    """Map ``/m/<name>/<rel>`` to a file, only if it is the report, a heat map or a clip."""
    if not name or name.startswith(".") or "/" in name or "\\" in name:
        return None
    rel = rel or REPORT_FILE
    parts = rel.split("/")
    if any(p in ("", ".", "..") or "\\" in p or ":" in p for p in parts):
        return None
    if rel != REPORT_FILE and not (len(parts) == 2 and parts[0] in _PUBLIC_DIRS):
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


def make_handler(work_dir: Path, allowed_hosts: frozenset[str]) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "padel-web"

        def log_message(self, format: str, *args: Any) -> None:
            """No request log: paths could carry match names."""

        def _send(self, status: HTTPStatus, body: bytes, ctype: str, extra: dict[str, str]) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", _CSP)
            self.send_header("Cache-Control", "no-store")
            for k, v in extra.items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _text(self, status: HTTPStatus, text: str) -> None:
            self._send(status, text.encode("utf-8"), "text/html; charset=utf-8", {})

        def do_HEAD(self) -> None:
            self.do_GET()

        def do_GET(self) -> None:
            if self.headers.get("Host", "") not in allowed_hosts:  # DNS rebinding protection
                self._text(HTTPStatus.FORBIDDEN, "No permitido.")
                return
            path = self.path.split("?", 1)[0].split("#", 1)[0]
            if path == "/":
                self._text(HTTPStatus.OK, render_index(list_matches(work_dir)))
                return
            if path.startswith("/m/"):
                name, sep, rel = path[3:].partition("/")
                if "%" in path:
                    self._text(HTTPStatus.NOT_FOUND, "No encontrado.")
                    return
                if not sep and name:
                    self.send_response(HTTPStatus.MOVED_PERMANENTLY)
                    self.send_header("Location", f"/m/{name}/")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                file = resolve_public_file(work_dir, name, rel)
                if file is not None:
                    self._serve_file(file)
                    return
            self._text(HTTPStatus.NOT_FOUND, "No encontrado.")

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
            with file.open("rb") as fh:
                fh.seek(start)
                body = fh.read(end - start + 1)
            self._send(status, body, ctype, extra)

    return Handler


def create_server(work_dir: Path, port: int = DEFAULT_PORT) -> ThreadingHTTPServer:
    """Server bound to this computer only. ``port`` 0 picks a free one (tests)."""
    server = ThreadingHTTPServer((HOST, port), BaseHTTPRequestHandler)
    real_port = server.server_address[1]
    hosts = frozenset({f"127.0.0.1:{real_port}", f"localhost:{real_port}"})
    server.RequestHandlerClass = make_handler(work_dir, hosts)
    return server
