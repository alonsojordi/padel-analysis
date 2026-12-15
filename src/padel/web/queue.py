"""Queue of matches to process (A1): one heavy job at a time, state kept on disk.

``cola.json`` in the work folder lists the matches. Each one runs in its own process (see
``worker.py``), so cancelling is just stopping that process and the web stays responsive. What a
stage already computed (chunks, files) is kept, so a cancelled or interrupted match resumes where
it was. The worker reports its progress in ``progreso.json`` inside the match folder.
"""

from __future__ import annotations

import contextlib
import json
import subprocess  # the worker is started with a fixed command line
import sys
import threading
import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Literal, Protocol

from pydantic import BaseModel, ValidationError

from padel.config import Settings
from padel.players.who import EXIT_WHO
from padel.web.power import keep_awake

QUEUE_FILE = "cola.json"
PROGRESS_FILE = "progreso.json"
# Share of the total time of each step, measured on a real match (detection dominates).
STEP_WEIGHTS = (0.85, 0.01, 0.01, 0.13)
BALL_STEP_NAME = "Siguiendo la bola dentro de los puntos"
TASKS = ("process", "ball")
STEP_NAMES = (
    "Buscando jugadores",
    "Calculando metros y mapas de calor",
    "Buscando los puntos",
    "Creando el informe y los clips",
)
State = Literal["waiting", "running", "who", "done", "error", "cancelled"]
ACTIVE: tuple[State, ...] = ("waiting", "running")
UNEXPECTED_STOP = "El procesado se ha detenido de forma inesperada. Puedes continuarlo."


class QueueError(Exception):
    """Cannot do that now. The message is safe to show."""


class QueueItem(BaseModel):
    match: str
    state: State = "waiting"
    error: str = ""
    resumed: bool = False  # restarted after a cut, to tell the user
    enqueued_at: float = 0.0
    task: str = "process"  # process (whole pipeline) or ball (follow the ball in the points)


class Handle(Protocol):
    def wait(self) -> int: ...
    def terminate(self) -> None: ...


Launcher = Callable[[str, str], Handle]


class SubprocessHandle:
    def __init__(self, proc: subprocess.Popen[bytes]) -> None:
        self._proc = proc

    def wait(self) -> int:
        return self._proc.wait()

    def terminate(self) -> None:
        with contextlib.suppress(OSError):
            self._proc.terminate()


def subprocess_launcher(settings: Settings) -> Launcher:
    """Start ``python -m padel.web.worker <match>``; settings travel through its stdin.

    The pipe stays open on purpose: if this server dies, the worker sees it close and stops
    instead of going on alone. On Windows it runs with below-normal priority so the laptop stays
    usable.
    """

    def launch(match: str, task: str = "process") -> Handle:
        flags = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
        proc = subprocess.Popen(  # noqa: S603
            [sys.executable, "-m", "padel.web.worker", match, task],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
        )
        assert proc.stdin is not None  # noqa: S101
        proc.stdin.write(settings.model_dump_json().encode("utf-8") + b"\n")
        proc.stdin.flush()
        return SubprocessHandle(proc)

    return launch


def read_progress(match_dir: Path) -> dict[str, object] | None:
    try:
        data = json.loads((match_dir / PROGRESS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def total_eta_seconds(step: int, done: float, total: float, step_eta: float | None) -> float | None:
    """Time left in the whole job. Detection (step 0) dominates and is the only long step before
    the clips, so while it runs the later steps are added in proportion to their weights."""
    if step_eta is None:
        return None
    if step != 0 or total <= 0 or done >= total:
        return step_eta
    unit = step_eta / (STEP_WEIGHTS[0] * (1 - done / total))  # seconds per whole job
    return step_eta + unit * sum(STEP_WEIGHTS[1:])


def _num(progress: dict[str, object], key: str) -> float | None:
    value = progress.get(key)
    return float(value) if isinstance(value, int | float) else None


def eta_seconds(progress: dict[str, object], now: float) -> float | None:
    """Time left in the current step, from the real pace of this run (``None`` if unknown)."""
    done, total = _num(progress, "done"), _num(progress, "total")
    baseline, started = _num(progress, "baseline"), _num(progress, "step_started")
    if done is None or total is None or baseline is None or started is None:
        return None
    if total <= 0:
        return None
    if done >= total:
        return 0.0
    made = done - baseline
    if made <= 0:
        return None
    return max(0.0, (now - started) / made * (total - done))


class ProcessingQueue:
    def __init__(
        self,
        work_dir: Path,
        launcher: Launcher,
        awake: Callable[[], AbstractContextManager[None]] = keep_awake,
    ) -> None:
        self._work = work_dir
        self._launcher = launcher
        self._awake = awake
        self._lock = threading.RLock()
        self._handle: Handle | None = None

    # -- file -----------------------------------------------------------------------------
    def _load(self) -> list[QueueItem]:
        try:
            raw = json.loads((self._work / QUEUE_FILE).read_text(encoding="utf-8"))
            return [QueueItem.model_validate(i) for i in raw["items"]]
        except (OSError, ValueError, KeyError, TypeError, ValidationError):
            return []

    def _save(self, items: list[QueueItem]) -> None:
        self._work.mkdir(parents=True, exist_ok=True)
        tmp = self._work / f"{QUEUE_FILE}.tmp"
        tmp.write_text(json.dumps({"items": [i.model_dump() for i in items]}), encoding="utf-8")
        tmp.replace(self._work / QUEUE_FILE)

    # -- actions --------------------------------------------------------------------------
    def enqueue(self, match: str, task: str = "process") -> None:
        if task not in TASKS:
            raise QueueError("Tarea desconocida.")
        with self._lock:
            items = self._load()
            for item in items:
                if item.match == match and item.state in ACTIVE:
                    raise QueueError("Ese partido ya está en la cola.")
            items = [i for i in items if i.match != match]
            items.append(QueueItem(match=match, enqueued_at=time.time(), task=task))
            self._save(items)
            self._pump()

    def cancel(self, match: str) -> None:
        """Stop a running match (what it computed is kept) or take a waiting one off the queue."""
        with self._lock:
            items = self._load()
            handle = None
            for item in items:
                if item.match == match and item.state in ACTIVE:
                    if item.state == "running":
                        handle = self._handle
                    item.state = "cancelled"
                    break
            else:
                raise QueueError("Ese partido no está en la cola.")
            self._save(items)
        if handle is not None:
            handle.terminate()

    def recover(self) -> list[str]:
        """After a restart: whatever was running when the server stopped goes first again."""
        with self._lock:
            items = self._load()
            resumed = [i for i in items if i.state == "running"]
            for item in resumed:
                item.state, item.resumed = "waiting", True
            items.sort(key=lambda i: (not i.resumed, i.enqueued_at))
            self._save(items)
            self._pump()
            return [i.match for i in resumed]

    # -- state ----------------------------------------------------------------------------
    def status(self, now: float | None = None) -> list[dict[str, object]]:
        now = time.time() if now is None else now
        out: list[dict[str, object]] = []
        for item in self._load():
            entry: dict[str, object] = {
                "match": item.match,
                "state": item.state,
                "error": item.error,
                "resumed": item.resumed,
                "task": item.task,
            }
            if item.state == "running":
                progress = read_progress(self._work / item.match) or {}
                step = int(_num(progress, "step") or 0)
                done, total = _num(progress, "done") or 0.0, _num(progress, "total") or 0.0
                step_eta = eta_seconds(progress, now)
                if item.task == "ball":
                    entry.update(
                        step=0,
                        steps=1,
                        step_name=BALL_STEP_NAME,
                        percent=round(100 * done / total) if total else 0,
                        eta_s=step_eta,
                    )
                    out.append(entry)
                    continue
                entry.update(
                    step=step,
                    steps=len(STEP_NAMES),
                    step_name=STEP_NAMES[min(step, len(STEP_NAMES) - 1)],
                    percent=round(100 * done / total) if total else 0,
                    eta_s=total_eta_seconds(step, done, total, step_eta),
                )
            out.append(entry)
        return out

    # -- running --------------------------------------------------------------------------
    def _pump(self) -> None:
        with self._lock:
            if self._handle is not None:
                return
            items = self._load()
            nxt = next((i for i in items if i.state == "waiting"), None)
            if nxt is None:
                return
            (self._work / nxt.match / PROGRESS_FILE).unlink(missing_ok=True)
            try:
                handle = self._launcher(nxt.match, nxt.task)
            except OSError:
                nxt.state, nxt.error = "error", "No se ha podido arrancar el procesado."
                self._save(items)
                return
            nxt.state, nxt.error = "running", ""
            self._save(items)
            self._handle = handle
            threading.Thread(target=self._watch, args=(nxt.match, handle), daemon=True).start()

    def _watch(self, match: str, handle: Handle) -> None:
        with self._awake():
            code = handle.wait()
        with self._lock:
            self._handle = None
            items = self._load()
            for item in items:
                if item.match == match and item.state == "running":
                    if code == 0:
                        item.state = "done"
                    elif code == EXIT_WHO:
                        item.state = "who"  # waits for the user; the heavy slot is free
                    else:
                        item.state = "error"
                        progress = read_progress(self._work / match) or {}
                        item.error = str(progress.get("error") or UNEXPECTED_STOP)
            self._save(items)
            self._pump()
