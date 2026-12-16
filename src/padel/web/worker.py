"""Process one match in its own process: ``python -m padel.web.worker <match>``.

Settings arrive as one JSON line on stdin. The process stops if stdin closes (the server is
gone). Progress goes to ``progreso.json`` in the match folder; stages resume by themselves.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
import traceback
from collections.abc import Callable
from pathlib import Path

from padel import pipeline
from padel.config import Settings
from padel.players import who
from padel.web.queue import BALL_STEP_NAME, PROGRESS_FILE, STEP_NAMES

WRITE_EVERY_S = 0.5
EXIT_PARENT_GONE = 3
BALL_FPS = 60.0  # frames per second followed: the model was fitted at 60 (20 failed, docs/06)
ERROR_LOG = "procesado_error.txt"  # traceback for debugging; stays in the match folder


class ProgressFile:
    """Writes ``progreso.json`` atomically, at most twice a second."""

    def __init__(self, match_dir: Path) -> None:
        self._dir = match_dir
        self.step = -1
        self._baseline = 0
        self._started = time.time()
        self._last = 0.0

    def start_step(self, step: int) -> None:
        self.step, self._baseline, self._started = step, -1, time.time()
        self.update(0, 0, force=True)

    def update(self, done: int, total: int, *, force: bool = False) -> None:
        if self._baseline < 0:
            self._baseline = done  # chunks done by an earlier run do not count for the pace
        now = time.time()
        if not force and done < total and now - self._last < WRITE_EVERY_S:
            return
        self._last = now
        self._write(
            {
                "state": "running",
                "step": self.step,
                "done": done,
                "total": total,
                "baseline": self._baseline,
                "step_started": self._started,
            }
        )

    def finish(self, error: str = "", state: str = "") -> None:
        state = state or ("error" if error else "done")
        self._write({"state": state, "error": error, "step": self.step})

    def _write(self, data: dict[str, object]) -> None:
        tmp = self._dir / f"{PROGRESS_FILE}.tmp"
        tmp.write_text(json.dumps(data), encoding="utf-8")
        tmp.replace(self._dir / PROGRESS_FILE)


def _stop_when_parent_dies() -> None:
    sys.stdin.buffer.read()  # blocks until the server closes the pipe (or dies)
    os._exit(EXIT_PARENT_GONE)


def run(settings: Settings, match: str, task: str = "process") -> int:
    match_dir = settings.paths.work_dir / match
    progress = ProgressFile(match_dir)

    def stage(index: int, fn: Callable[[Callable[[int, int], None]], object]) -> None:
        progress.start_step(index)
        fn(progress.update)
        progress.update(1, 1, force=True)

    try:
        if task == "ball":
            stage(0, lambda p: pipeline.track_ball_in_points(settings, match, BALL_FPS, p))
            progress.finish()
            return 0
        stage(0, lambda p: pipeline.detect_and_track(settings, match, p))
        if not who.is_confirmed(match_dir):
            pipeline.prepare_who(settings, match)
            progress.finish("", state="who")
            return who.EXIT_WHO
        stage(1, lambda p: pipeline.compute_match_metrics(settings, match, p))
        stage(2, lambda _p: pipeline.find_match_points(settings, match))
        stage(3, lambda p: pipeline.build_report(settings, match, p))
    except pipeline.PipelineError as exc:
        progress.finish(str(exc))
        return 1
    except Exception:
        (match_dir / ERROR_LOG).write_text(traceback.format_exc(), encoding="utf-8")
        what = BALL_STEP_NAME if task == "ball" else STEP_NAMES[max(progress.step, 0)]
        progress.finish(f"Algo ha fallado en «{what}». Puedes reintentarlo.")
        return 1
    progress.finish()
    return 0


def main(argv: list[str]) -> int:
    if len(argv) not in (2, 3) or (len(argv) == 3 and argv[2] not in ("process", "ball")):
        return 2
    settings = Settings.model_validate_json(sys.stdin.buffer.readline())
    threading.Thread(target=_stop_when_parent_dies, daemon=True).start()
    return run(settings, argv[1], argv[2] if len(argv) == 3 else "process")


if __name__ == "__main__":
    code = main(sys.argv)
    # Leave at once: the thread watching stdin would make a normal exit abort.
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)
