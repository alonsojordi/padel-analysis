"""Tiny background job runner: long tasks (import, calibration frames) must not freeze the page."""

from __future__ import annotations

import secrets
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Job:
    state: str = "running"  # running | done | error
    result: dict[str, Any] = field(default_factory=dict)
    error: str = ""


class Jobs:
    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()

    def start(
        self, task: Callable[[], dict[str, Any]], expected: tuple[type[Exception], ...]
    ) -> str:
        """Run ``task`` in a thread. Exceptions in ``expected`` become a user-facing message."""
        job_id = secrets.token_hex(8)
        job = Job()
        with self._lock:
            self._jobs[job_id] = job

        def run() -> None:
            try:
                job.result = task()
                job.state = "done"
            except expected as exc:
                job.error, job.state = str(exc), "error"
            except Exception:  # never leak details (paths) to the page
                job.error, job.state = "Algo ha fallado. Inténtalo de nuevo.", "error"

        threading.Thread(target=run, daemon=True).start()
        return job_id

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)
