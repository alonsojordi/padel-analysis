"""Where the time goes (T-80): a tiny accumulator of seconds per named part.

Used by ``padel process`` to write ``perfil.json`` in the match folder. Measuring costs well under
a microsecond per call, so it is always on.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path

PROFILE_FILE = "perfil.json"


class Timings:
    """Seconds and calls per part, in the order the parts first appear."""

    def __init__(self) -> None:
        self.seconds: dict[str, float] = {}
        self.calls: dict[str, int] = {}
        self._lock = threading.Lock()  # two tiles may be measured at the same time

    def add(self, part: str, seconds: float, calls: int = 1) -> None:
        with self._lock:
            self.seconds[part] = self.seconds.get(part, 0.0) + seconds
            self.calls[part] = self.calls.get(part, 0) + calls

    @contextmanager
    def measure(self, part: str) -> Iterator[None]:
        start = time.perf_counter()
        try:
            yield
        finally:
            self.add(part, time.perf_counter() - start)

    def summary(self, video_minutes: float) -> dict[str, dict[str, float]]:
        """Per part: total seconds, ms per call and minutes per minute of video."""
        out: dict[str, dict[str, float]] = {}
        for part, seconds in self.seconds.items():
            calls = max(self.calls[part], 1)
            out[part] = {
                "s": round(seconds, 2),
                "llamadas": calls,
                "ms_cada": round(1000 * seconds / calls, 2),
                "min_por_min": round(seconds / 60 / video_minutes, 3) if video_minutes else 0.0,
            }
        return out

    def save(self, path: Path, video_minutes: float, extra: dict[str, object]) -> Path:
        data = {**extra, "minutos_de_video": round(video_minutes, 2), "partes": {}}
        data["partes"] = self.summary(video_minutes)
        path.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
        return path


def maybe(timings: Timings | None, part: str) -> AbstractContextManager[None]:
    """``timings.measure(part)`` or a no-op when there is nothing to record into."""
    return timings.measure(part) if timings is not None else _noop()


@contextmanager
def _noop() -> Iterator[None]:
    yield
