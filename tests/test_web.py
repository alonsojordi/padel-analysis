import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import pytest

from padel.config import PathsConfig, Settings
from padel.web.server import create_server, list_matches, parse_range, resolve_public_file


def _make_work(tmp_path: Path) -> Path:
    work = tmp_path / "work"
    ready = work / "2026-01-02"
    (ready / "clips").mkdir(parents=True)
    (ready / "heatmaps").mkdir()
    (ready / "report.html").write_text("<html>informe</html>", encoding="utf-8")
    (ready / "clips" / "punto-01.mp4").write_bytes(bytes(range(100)))
    (ready / "heatmaps" / "J1_real.jpg").write_bytes(b"jpg")
    (ready / "positions.npz").write_bytes(b"secreto")
    (ready / "player_names.json").write_text('{"J1": "Nombre"}', encoding="utf-8")
    pending = work / "2026-01-01"
    pending.mkdir()
    (pending / "match.json").write_text("{}", encoding="utf-8")
    (work / "otra-cosa").mkdir()
    hidden = work / "_v0_orig"
    hidden.mkdir()
    (hidden / "match.json").write_text("{}", encoding="utf-8")
    (tmp_path / "secreto.txt").write_text("fuera", encoding="utf-8")
    return work


def test_list_matches(tmp_path: Path) -> None:
    got = list_matches(_make_work(tmp_path))
    assert [(e.name, e.ready, e.calibrated, e.has_points) for e in got] == [
        ("2026-01-02", True, False, False),
        ("2026-01-01", False, False, False),
    ]
    assert list_matches(tmp_path / "no-existe") == []


def test_resolve_only_public_files(tmp_path: Path) -> None:
    work = _make_work(tmp_path)
    assert resolve_public_file(work, "2026-01-02", "") is not None
    assert resolve_public_file(work, "2026-01-02", "clips/punto-01.mp4") is not None
    assert resolve_public_file(work, "2026-01-02", "heatmaps/J1_real.jpg") is not None
    for rel in ("positions.npz", "player_names.json", "clips/../positions.npz", "../x", "clips"):
        assert resolve_public_file(work, "2026-01-02", rel) is None
    for name in ("..", ".", "a/b", "a\\b", ""):
        assert resolve_public_file(work, name, "report.html") is None


def test_parse_range() -> None:
    assert parse_range("bytes=0-9", 100) == (0, 9)
    assert parse_range("bytes=90-", 100) == (90, 99)
    assert parse_range("bytes=-10", 100) == (90, 99)
    assert parse_range("bytes=0-999", 100) == (0, 99)
    assert parse_range("bytes=100-", 100) is None
    assert parse_range("bytes=5-2", 100) is None
    assert parse_range("items=0-1", 100) is None


@pytest.fixture
def base_url(tmp_path: Path) -> Iterator[str]:
    work = _make_work(tmp_path)
    paths = PathsConfig(videos_dir=tmp_path / "v", work_dir=work, models_dir=tmp_path / "m")
    server = create_server(Settings(paths=paths), 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def _get(url: str, headers: dict[str, str] | None = None) -> tuple[int, bytes, dict[str, str]]:
    req = urllib.request.Request(url, headers=headers or {})  # noqa: S310
    try:
        with urllib.request.urlopen(req) as r:  # noqa: S310
            return r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)


def test_index_and_report(base_url: str) -> None:
    status, body, _ = _get(base_url + "/")
    assert status == 200
    assert b"Ver informe" in body and b"2026-01-02" in body
    status, body, hdrs = _get(base_url + "/m/2026-01-02/")
    assert (status, body) == (200, b"<html>informe</html>")
    assert hdrs["X-Content-Type-Options"] == "nosniff"
    assert "Content-Security-Policy" in hdrs


def test_redirect_without_slash(base_url: str) -> None:
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a: object, **k: object) -> None:
            return None

    opener = urllib.request.build_opener(NoRedirect)
    with pytest.raises(urllib.error.HTTPError) as exc:
        opener.open(base_url + "/m/2026-01-02")
    assert exc.value.code == 301
    assert exc.value.headers["Location"] == "/m/2026-01-02/"


def test_clip_with_range(base_url: str) -> None:
    status, body, hdrs = _get(
        base_url + "/m/2026-01-02/clips/punto-01.mp4", {"Range": "bytes=10-19"}
    )
    assert status == 206 and body == bytes(range(10, 20))
    assert hdrs["Content-Range"] == "bytes 10-19/100"
    status, _, _ = _get(base_url + "/m/2026-01-02/clips/punto-01.mp4", {"Range": "bytes=500-"})
    assert status == 416


@pytest.mark.parametrize(
    "path",
    [
        "/m/2026-01-02/positions.npz",
        "/m/2026-01-02/player_names.json",
        "/m/2026-01-02/../../secreto.txt",
        "/m/2026-01-02/%2e%2e/%2e%2e/secreto.txt",
        "/m/2026-01-01/",
        "/otra",
    ],
)
def test_not_found(base_url: str, path: str) -> None:
    status, _, _ = _get(base_url + path)
    assert status == 404


def test_rejects_foreign_host(base_url: str) -> None:
    status, _, _ = _get(base_url + "/", {"Host": "malo.example"})
    assert status == 403


def _post(url: str, body: object, headers: dict[str, str] | None = None) -> tuple[int, dict]:  # type: ignore[type-arg]
    import json

    hdrs = {"X-Padel": "1", "Content-Type": "application/json", **(headers or {})}
    req = urllib.request.Request(url, json.dumps(body).encode(), hdrs, method="POST")  # noqa: S310
    try:
        with urllib.request.urlopen(req) as r:  # noqa: S310
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_post_needs_header_and_local_origin(base_url: str) -> None:
    import json

    req = urllib.request.Request(  # noqa: S310
        base_url + "/api/importar", b"{}", {"Content-Type": "application/json"}, method="POST"
    )
    with pytest.raises(urllib.error.HTTPError) as exc:
        urllib.request.urlopen(req)  # noqa: S310
    assert exc.value.code == 403
    status, _ = _post(base_url + "/api/importar", {}, {"Origin": "http://malo.example"})
    assert status == 403
    status, body = _post(base_url + "/api/importar", {})
    assert status == 200 and "error" in body
    assert json.dumps(body)  # plain JSON


def test_pages_and_job_state(base_url: str) -> None:
    for path in ("/nuevo", "/calibrar/2026-01-01"):
        status, body, _ = _get(base_url + path)
        assert status == 200 and b"<script>" in body
    status, _, _ = _get(base_url + "/calibrar/..%2Fx")
    assert status == 404
    status, body, _ = _get(base_url + "/api/trabajos/nada")
    assert b"error" in body
    status, body, _ = _get(base_url + "/")
    assert b"Calibrar" in body and b"_v0_orig" not in body


def test_unknown_video_token_is_refused(base_url: str) -> None:
    status, body = _post(base_url + "/api/importar", {"video": "../../etc/passwd"})
    assert status == 200 and body["error"]


def test_video_token_expires(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from padel.web import server as srv

    video = tmp_path / "v.mov"
    video.write_bytes(b"x")
    paths = PathsConfig(videos_dir=tmp_path, work_dir=tmp_path / "w", models_dir=tmp_path)
    app = srv.WebApp(Settings(paths=paths))
    token = app.offer(video)["token"]
    assert app.video_for(token) == video
    assert app.video_for("otro") is None
    now = srv.time.monotonic()
    monkeypatch.setattr(srv.time, "monotonic", lambda: now + srv.TOKEN_TTL_S + 1)
    assert app.video_for(token) is None


def test_queue_routes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import json

    from padel import pipeline
    from padel.web.queue import ProcessingQueue

    class Idle:
        def wait(self) -> int:
            threading.Event().wait(5)
            return 1

        def terminate(self) -> None:
            pass

    work = _make_work(tmp_path)
    queue = ProcessingQueue(work, lambda m, t="process": Idle())
    monkeypatch.setattr(pipeline, "check_ready_to_process", lambda s, m: None)
    paths = PathsConfig(videos_dir=tmp_path / "v", work_dir=work, models_dir=tmp_path / "m")
    server = create_server(Settings(paths=paths), 0, queue=queue)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        assert _post(url + "/api/cola/2026-01-01/encolar", {})[1] == {"ok": True}
        assert "error" in _post(url + "/api/cola/2026-01-01/encolar", {})[1]
        _status, body, _ = _get(url + "/api/cola")
        assert json.loads(body)["items"][0]["state"] == "running"
        assert _post(url + "/api/cola/2026-01-01/cancelar", {})[1] == {"ok": True}
        assert _post(url + "/api/cola/..%2Fx/encolar", {})[0] == 404
        assert _post(url + "/api/cola/2026-01-01/borrar", {})[0] == 404
    finally:
        server.shutdown()
        server.server_close()


def test_large_file_is_streamed_in_pieces(base_url: str, tmp_path: Path) -> None:
    clip = tmp_path / "work" / "2026-01-02" / "clips" / "punto-02.mp4"
    clip.write_bytes(bytes(range(256)) * 3000)  # 768 KB: more than one piece
    status, body, _ = _get(base_url + "/m/2026-01-02/clips/punto-02.mp4")
    assert status == 200 and body == clip.read_bytes()


def test_who_routes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import json

    from padel.players import who
    from padel.players.identity import Frame, PlayerState, TrackResult
    from padel.players.track_stage import Segment, Tracks
    from padel.web import server as srv
    from padel.web.queue import ProcessingQueue

    work = _make_work(tmp_path)
    match_dir = work / "2026-01-02"
    frames = [
        Frame(
            t=float(t),
            players=[
                PlayerState(
                    player_id=pid, state="seen", x=x, y=5.0, box=(x * 100, 0.0, x * 100 + 50, 99.0)
                )
                for pid, x in (("J1", 0.5), ("J2", 3.5), ("J3", 6.5), ("J4", 9.5))
            ],
        )
        for t in range(10, 20)
    ]
    tracks = Tracks(
        result=TrackResult(frames=frames, identity_breaks=[]),
        segments=[Segment(start=0.0, end=30.0, seen_fraction=1.0, doubtful_fraction=0.0)],
    )
    (match_dir / "tracks.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(srv, "load_tracks", lambda d: tracks)
    monkeypatch.setattr(srv.pipeline, "check_ready_to_process", lambda s, m: None)

    class Video:
        def frame_at(self, t: float):  # type: ignore[no-untyped-def]
            import numpy as np

            return np.zeros((100, 400, 3), dtype=np.uint8)

    who.prepare(match_dir, tracks, Video(), 0.0)  # type: ignore[arg-type]

    class Blocked:
        def wait(self) -> int:
            threading.Event().wait(5)
            return 1

        def terminate(self) -> None:
            pass

    queue = ProcessingQueue(work, lambda m, t="process": Blocked())
    paths = PathsConfig(videos_dir=tmp_path / "v", work_dir=work, models_dir=tmp_path / "m")
    app = srv.WebApp(Settings(paths=paths), queue)

    data = app.who_data("2026-01-02")
    assert data["players"] == ["J1", "J2", "J3", "J4"] and len(data["images"]) >= who.MIN_CONFIRMED  # type: ignore[arg-type]
    good = ["J1", "J2", "J3", "J4"]
    n = len(data["images"])  # type: ignore[arg-type]
    answers = [good] * n
    names = {"J1": "A", "J2": "B", "J3": "C", "J4": "D"}
    assert "error" in app.who_save("2026-01-02", {"answers": answers, "names": {"J1": "A"}})
    assert "error" in app.who_save("2026-01-02", {"answers": [None] * n, "names": names})
    assert app.who_save("2026-01-02", {"answers": answers, "names": names}) == {"ok": True}
    assert json.loads((match_dir / "player_names.json").read_text(encoding="utf-8")) == names
    assert who.is_confirmed(match_dir)
    assert "error" in app.who_reset("2026-01-02")  # it is queued right now
    assert app.who_skip("nada") == {"error": "No encuentro ese partido."}


def _real_match(work: Path, name: str) -> Path:
    from datetime import UTC, datetime

    from padel.core.match import MatchInfo
    from padel.video.probe import VideoMeta

    meta = VideoMeta(
        duration_s=600.0, width=1920, height=1080, fps=30.0, frame_count=None, codec="hevc",
        pix_fmt=None, color_transfer=None, rotation_deg=0, created_at=None,
    )  # fmt: skip
    info = MatchInfo(
        name=name, source_file="a.mov", source_size=1, source=meta,
        ingested_at=datetime.now(tz=UTC),
    )  # fmt: skip
    match_dir = work / name
    match_dir.mkdir(parents=True, exist_ok=True)
    (match_dir / "match.json").write_text(info.model_dump_json(), encoding="utf-8")
    return match_dir


def test_review_routes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from padel import pipeline
    from padel.points.segment import Point, save_points
    from padel.web import server as srv

    work = tmp_path / "w"
    match_dir = _real_match(work, "m1")
    save_points(match_dir, [Point(10, 30, 0.9, 1.0), Point(40, 50, 0.3, 1.0)])
    paths = PathsConfig(videos_dir=tmp_path, work_dir=work, models_dir=tmp_path)
    app = srv.WebApp(Settings(paths=paths))

    state = app.review_state("m1")
    assert [p["id"] for p in state["points"]] == [1, 2]  # type: ignore[union-attr]
    assert state["duration"] == 600.0
    state = app.review_action(
        "m1", "cambiar", {"id": 2, "fields": {"winner": "B", "status": "reviewed"}}
    )
    assert state["summary"] == {"total": 2, "reviewed": 1, "won_a": 0, "won_b": 1}
    assert "error" in app.review_action("m1", "cambiar", {"id": 2, "fields": {"start": 49.9}})
    assert "error" in app.review_action("m1", "cambiar", {"id": 2, "fields": {"nope": 1}})
    assert "error" in app.review_action("m1", "partir", {"id": 1})  # missing the moment
    state = app.review_action("m1", "anadir", {"start": 100, "end": 110})
    assert state["created"] == 3 and len(state["points"]) == 3  # type: ignore[arg-type]
    state = app.review_action("m1", "deshacer", {})
    assert len(state["points"]) == 2  # type: ignore[arg-type]
    state = app.review_action("m1", "terminar", {})
    assert state["finished"] is True
    assert (match_dir / "points_truth_revision.csv").is_file()
    assert "error" in app.review_action("nada", "deshacer", {})
    assert "error" in app.review_action("m1", "volar", {})

    monkeypatch.setattr(pipeline, "cut_window", lambda *a, **k: ("v_x.mp4", 4.0, 36.0))
    monkeypatch.setattr(pipeline, "has_filter", lambda *a, **k: False)
    (tmp_path / "a.mov").write_bytes(b"x")
    info = srv.load_match(match_dir)
    assert info is not None
    out = pipeline.cut_review_clip(Settings(paths=paths), "m1", 4.0, 36.0)
    assert out == {"file": "v_x.mp4", "start": 4.0, "end": 36.0}


def test_review_link_appears_once_there_are_points(tmp_path: Path) -> None:
    from padel.web.server import render_index

    work = _make_work(tmp_path)
    (work / "2026-01-01" / "calibration.json").write_text("{}", encoding="utf-8")
    assert "/revisar/2026-01-01" not in render_index(list_matches(work))
    (work / "2026-01-01" / "points.json").write_text("[]", encoding="utf-8")
    assert "/revisar/2026-01-01" in render_index(list_matches(work))


def test_ball_button_needs_points_and_model(tmp_path: Path) -> None:
    from padel.web import server as srv
    from padel.web.queue import ProcessingQueue

    work = tmp_path / "w"
    match_dir = _real_match(work, "m1")
    paths = PathsConfig(videos_dir=tmp_path, work_dir=work, models_dir=tmp_path)

    class Quiet:
        def wait(self) -> int:
            threading.Event().wait(0.2)
            return 0

        def terminate(self) -> None:
            pass

    queue = ProcessingQueue(work, lambda m, t="process": Quiet())
    app = srv.WebApp(Settings(paths=paths), queue=queue)
    assert "error" in app.enqueue_ball("m1")  # no points yet
    from padel.points.segment import Point, save_points

    save_points(match_dir, [Point(10, 30, 0.9, 1.0)])
    assert "modelo" in str(app.enqueue_ball("m1"))
    (tmp_path / "tracknet-v3.onnx").write_bytes(b"x")
    assert app.enqueue_ball("m1") == {"ok": True}
    assert app.queue.status()[0]["task"] == "ball"


def test_guide_page_and_start_box(tmp_path: Path) -> None:
    from padel.web import pages
    from padel.web.server import render_index

    guide = pages.guide_page()
    assert "Atajos de teclado" in guide and "Privacidad" in guide
    assert 'href="/guia"' in render_index([])  # link on every page and the start box
    assert 'id="inicio"' in render_index([])
