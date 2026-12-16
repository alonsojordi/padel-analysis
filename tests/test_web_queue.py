import json
import threading
from contextlib import nullcontext
from pathlib import Path

import pytest

from padel.web import worker
from padel.web.queue import (
    PROGRESS_FILE,
    QUEUE_FILE,
    ProcessingQueue,
    QueueError,
    eta_seconds,
)


class FakeHandle:
    def __init__(self) -> None:
        self.done = threading.Event()
        self.code = 0
        self.terminated = False

    def wait(self) -> int:
        self.done.wait(5)
        return self.code

    def terminate(self) -> None:
        self.terminated = True
        self.code = -15
        self.done.set()


class FakeLauncher:
    def __init__(self) -> None:
        self.handles: dict[str, FakeHandle] = {}
        self.started: list[str] = []
        self.tasks: list[str] = []

    def __call__(self, match: str, task: str = "process") -> FakeHandle:
        self.started.append(match)
        self.tasks.append(task)
        self.handles[match] = FakeHandle()
        return self.handles[match]


def _queue(tmp_path: Path) -> tuple[ProcessingQueue, FakeLauncher]:
    launcher = FakeLauncher()
    for name in ("a", "b", "c"):
        (tmp_path / name).mkdir(exist_ok=True)
    return ProcessingQueue(tmp_path, launcher, nullcontext), launcher


def _states(q: ProcessingQueue) -> dict[str, str]:
    return {str(i["match"]): str(i["state"]) for i in q.status()}


def _settle(q: ProcessingQueue, want: dict[str, str]) -> None:
    for _ in range(200):
        if _states(q) == want:
            return
        threading.Event().wait(0.01)
    assert _states(q) == want


def test_one_job_at_a_time_in_order(tmp_path: Path) -> None:
    q, launcher = _queue(tmp_path)
    q.enqueue("a")
    q.enqueue("b")
    assert launcher.started == ["a"]
    assert _states(q) == {"a": "running", "b": "waiting"}
    launcher.handles["a"].done.set()
    _settle(q, {"a": "done", "b": "running"})
    assert launcher.started == ["a", "b"]


def test_cannot_enqueue_twice(tmp_path: Path) -> None:
    q, _ = _queue(tmp_path)
    q.enqueue("a")
    with pytest.raises(QueueError):
        q.enqueue("a")


def test_cancel_running_keeps_data_and_starts_next(tmp_path: Path) -> None:
    q, launcher = _queue(tmp_path)
    q.enqueue("a")
    q.enqueue("b")
    q.cancel("a")
    assert launcher.handles["a"].terminated
    _settle(q, {"a": "cancelled", "b": "running"})
    q.enqueue("a")  # "continue": it can be queued again
    assert _states(q)["a"] == "waiting"


def test_cancel_waiting(tmp_path: Path) -> None:
    q, _ = _queue(tmp_path)
    q.enqueue("a")
    q.enqueue("b")
    q.cancel("b")
    assert _states(q) == {"a": "running", "b": "cancelled"}
    with pytest.raises(QueueError):
        q.cancel("c")


def test_error_message_comes_from_worker(tmp_path: Path) -> None:
    q, launcher = _queue(tmp_path)
    q.enqueue("a")
    (tmp_path / "a" / PROGRESS_FILE).write_text(
        json.dumps({"state": "error", "error": "Falta el detector"}), encoding="utf-8"
    )
    launcher.handles["a"].code = 1
    launcher.handles["a"].done.set()
    _settle(q, {"a": "error"})
    assert q.status()[0]["error"] == "Falta el detector"


def test_unexpected_stop_has_a_message(tmp_path: Path) -> None:
    q, launcher = _queue(tmp_path)
    q.enqueue("a")
    launcher.handles["a"].code = 1
    launcher.handles["a"].done.set()
    _settle(q, {"a": "error"})
    assert "inesperada" in str(q.status()[0]["error"])


def test_recover_resumes_what_was_running_first(tmp_path: Path) -> None:
    items = [
        {"match": "b", "state": "waiting", "enqueued_at": 1.0},
        {"match": "a", "state": "running", "enqueued_at": 2.0},
    ]
    (tmp_path / QUEUE_FILE).write_text(json.dumps({"items": items}), encoding="utf-8")
    q, launcher = _queue(tmp_path)
    assert q.recover() == ["a"]
    assert launcher.started == ["a"]
    assert q.status()[0]["resumed"] is True


def test_status_shows_progress_and_eta(tmp_path: Path) -> None:
    q, _ = _queue(tmp_path)
    q.enqueue("a")
    prog = {"step": 0, "done": 30, "total": 100, "baseline": 10, "step_started": 1000.0}
    (tmp_path / "a" / PROGRESS_FILE).write_text(json.dumps(prog), encoding="utf-8")
    entry = q.status(now=1100.0)[0]
    assert entry["percent"] == 30 and entry["step_name"] == "Buscando jugadores"
    # 20 chunks in 100 s -> 70 left at 5 s each = 350 s; the later steps add their share (15 %)
    assert entry["eta_s"] == pytest.approx(350.0 + 350.0 / (0.85 * 0.7) * 0.15)


def test_eta_unknown_until_progress_is_made() -> None:
    base = {"done": 5, "total": 100, "baseline": 5, "step_started": 0.0}
    assert eta_seconds(base, 10.0) is None  # resumed run: nothing made yet
    assert eta_seconds({"done": 100, "total": 100, "baseline": 0, "step_started": 0.0}, 9.0) == 0.0
    assert eta_seconds({}, 0.0) is None


def test_corrupt_queue_file_is_ignored(tmp_path: Path) -> None:
    (tmp_path / QUEUE_FILE).write_text("{no json", encoding="utf-8")
    q, _ = _queue(tmp_path)
    assert q.status() == []


def test_worker_runs_all_steps_and_writes_progress(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from padel import pipeline
    from padel.config import PathsConfig, Settings
    from padel.players import who

    (tmp_path / "w" / "m1").mkdir(parents=True)
    who.skip(tmp_path / "w" / "m1")  # identities already dealt with
    calls: list[str] = []

    def fake(name: str):  # type: ignore[no-untyped-def]
        def run(settings, match, progress=None, *a, **k):  # type: ignore[no-untyped-def]
            calls.append(name)
            if progress:
                progress(1, 2)
                progress(2, 2)

        return run

    for fn in ("detect_and_track", "compute_match_metrics", "find_match_points", "build_report"):
        monkeypatch.setattr(pipeline, fn, fake(fn))
    paths = PathsConfig(videos_dir=tmp_path, work_dir=tmp_path / "w", models_dir=tmp_path)
    assert worker.run(Settings(paths=paths), "m1") == 0
    assert calls == [
        "detect_and_track",
        "compute_match_metrics",
        "find_match_points",
        "build_report",
    ]
    final = json.loads((tmp_path / "w" / "m1" / PROGRESS_FILE).read_text(encoding="utf-8"))
    assert final["state"] == "done"


def test_worker_reports_pipeline_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from padel import pipeline
    from padel.config import PathsConfig, Settings

    (tmp_path / "w" / "m1").mkdir(parents=True)

    def boom(*a: object, **k: object) -> None:
        raise pipeline.PipelineError("Falta el detector")

    monkeypatch.setattr(pipeline, "detect_and_track", boom)
    paths = PathsConfig(videos_dir=tmp_path, work_dir=tmp_path / "w", models_dir=tmp_path)
    assert worker.run(Settings(paths=paths), "m1") == 1
    final = json.loads((tmp_path / "w" / "m1" / PROGRESS_FILE).read_text(encoding="utf-8"))
    assert final == {"state": "error", "error": "Falta el detector", "step": 0}


def test_real_worker_process_reports_error_and_stops_with_parent(tmp_path: Path) -> None:
    import subprocess
    import sys

    from padel.config import PathsConfig, Settings

    work = tmp_path / "w"
    (work / "m1").mkdir(parents=True)
    paths = PathsConfig(videos_dir=tmp_path, work_dir=work, models_dir=tmp_path)
    proc = subprocess.Popen([sys.executable, "-m", "padel.web.worker", "m1"], stdin=subprocess.PIPE)
    assert proc.stdin is not None
    proc.stdin.write(Settings(paths=paths).model_dump_json().encode() + b"\n")
    proc.stdin.flush()
    assert proc.wait(timeout=60) == 1  # not imported/calibrated: clear error, not a crash
    final = json.loads((work / "m1" / PROGRESS_FILE).read_text(encoding="utf-8"))
    assert final["state"] == "error" and "calibra" in final["error"]
    proc.stdin.close()


def test_worker_exit_for_who_frees_the_slot(tmp_path: Path) -> None:
    from padel.players.who import EXIT_WHO

    q, launcher = _queue(tmp_path)
    q.enqueue("a")
    q.enqueue("b")
    launcher.handles["a"].code = EXIT_WHO
    launcher.handles["a"].done.set()
    _settle(q, {"a": "who", "b": "running"})
    with pytest.raises(QueueError):
        q.cancel("a")  # waiting for the user is not something to cancel


def _stub_pipeline(monkeypatch: pytest.MonkeyPatch, calls: list[str]) -> None:
    from padel import pipeline

    def fake(name: str):  # type: ignore[no-untyped-def]
        def run(*a, **k):  # type: ignore[no-untyped-def]
            calls.append(name)

        return run

    for fn in (
        "detect_and_track",
        "prepare_who",
        "compute_match_metrics",
        "find_match_points",
        "build_report",
    ):
        monkeypatch.setattr(pipeline, fn, fake(fn))


def test_worker_stops_for_who_before_metrics(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from padel.config import PathsConfig, Settings
    from padel.players.who import EXIT_WHO

    (tmp_path / "w" / "m1").mkdir(parents=True)
    calls: list[str] = []
    _stub_pipeline(monkeypatch, calls)
    paths = PathsConfig(videos_dir=tmp_path, work_dir=tmp_path / "w", models_dir=tmp_path)
    assert worker.run(Settings(paths=paths), "m1") == EXIT_WHO
    assert calls == ["detect_and_track", "prepare_who"]
    final = json.loads((tmp_path / "w" / "m1" / PROGRESS_FILE).read_text(encoding="utf-8"))
    assert final["state"] == "who"


def test_worker_goes_on_once_confirmed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from padel.config import PathsConfig, Settings
    from padel.players import who

    match_dir = tmp_path / "w" / "m1"
    match_dir.mkdir(parents=True)
    who.skip(match_dir)
    calls: list[str] = []
    _stub_pipeline(monkeypatch, calls)
    paths = PathsConfig(videos_dir=tmp_path, work_dir=tmp_path / "w", models_dir=tmp_path)
    assert worker.run(Settings(paths=paths), "m1") == 0
    assert calls == [
        "detect_and_track",
        "compute_match_metrics",
        "find_match_points",
        "build_report",
    ]


def test_ball_task_is_queued_and_reported(tmp_path: Path) -> None:
    q, launcher = _queue(tmp_path)
    q.enqueue("a", "ball")
    assert launcher.tasks == ["ball"]
    (item,) = q.status()
    assert item["task"] == "ball" and item["steps"] == 1
    assert "bola" in str(item["step_name"])
    with pytest.raises(QueueError):
        q.enqueue("b", "otra")
    with pytest.raises(QueueError):
        q.enqueue("a", "process")  # already active


def test_worker_ball_task_only_follows_the_ball(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from padel import pipeline
    from padel.config import PathsConfig, Settings

    (tmp_path / "w" / "m1").mkdir(parents=True)
    seen: list[float] = []

    def ball(settings, match, fps, progress=None, *a, **k):  # type: ignore[no-untyped-def]
        seen.append(fps)
        progress(1, 1)
        return {}

    def never(*a: object, **k: object) -> None:
        raise AssertionError("the full pipeline must not run")

    monkeypatch.setattr(pipeline, "track_ball_in_points", ball)
    monkeypatch.setattr(pipeline, "detect_and_track", never)
    paths = PathsConfig(videos_dir=tmp_path, work_dir=tmp_path / "w", models_dir=tmp_path)
    assert worker.run(Settings(paths=paths), "m1", "ball") == 0
    assert seen == [60.0]
    state = json.loads((tmp_path / "w" / "m1" / PROGRESS_FILE).read_text(encoding="utf-8"))
    assert state["state"] == "done"
