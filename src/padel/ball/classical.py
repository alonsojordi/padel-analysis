"""Classical ball baseline: three-frame difference to find small moving blobs + a Kalman filter.

The ball is a few pixels wide in the 720p proxy. A pixel that differs from both the previous and
the next frame belongs to something moving *at this frame*. Small compact blobs are ball
candidates; a constant-velocity Kalman filter picks the one that continues the track.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

import cv2
import numpy as np
import numpy.typing as npt

Image = npt.NDArray[np.uint8]

DIFF_THRESHOLD = 22
MIN_AREA = 4
MAX_AREA = 160
MAX_SIDE_PX = 24
MAX_ASPECT = 2.6
MIN_FILL = 0.45
GATE_PX = 45.0  # farthest a ball can move between two frames at 60 fps
INIT_HITS = 3  # consecutive linked candidates needed to start a track
MAX_MISSES = 6  # frames without candidate before the track is dropped


@dataclass(frozen=True)
class Candidate:
    x: float
    y: float
    area: float


@dataclass(frozen=True)
class BallObservation:
    """One tracked frame. ``seen`` is False when the position is only the filter's prediction."""

    frame: int
    x: float
    y: float
    seen: bool


class BallTracker(Protocol):
    """Anything that follows the ball through a sequence of BGR frames."""

    def track(
        self, frames: Sequence[Image], progress: Callable[[int, int], None] | None = None
    ) -> list[BallObservation]: ...


def find_candidates(prev: Image, cur: Image, nxt: Image) -> list[Candidate]:
    """Small compact blobs that moved at ``cur`` (grayscale uint8 inputs)."""
    d1 = cv2.absdiff(cur, prev)
    d2 = cv2.absdiff(cur, nxt)
    moving = (np.minimum(d1, d2) > DIFF_THRESHOLD).astype(np.uint8)
    moving = np.asarray(
        cv2.morphologyEx(moving, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)), dtype=np.uint8
    )
    count, _, stats, centroids = cv2.connectedComponentsWithStats(moving, connectivity=8)
    out: list[Candidate] = []
    for i in range(1, count):
        area = float(stats[i, cv2.CC_STAT_AREA])
        w = float(stats[i, cv2.CC_STAT_WIDTH])
        h = float(stats[i, cv2.CC_STAT_HEIGHT])
        if not MIN_AREA <= area <= MAX_AREA or max(w, h) > MAX_SIDE_PX:
            continue
        if max(w, h) / max(min(w, h), 1.0) > MAX_ASPECT or area / (w * h) < MIN_FILL:
            continue
        out.append(Candidate(float(centroids[i][0]), float(centroids[i][1]), area))
    return out


class _Kalman:
    """Constant-velocity filter on image pixels (state x, y, vx, vy)."""

    def __init__(self, x: float, y: float, vx: float = 0.0, vy: float = 0.0) -> None:
        self.s = np.array([x, y, vx, vy], dtype=np.float64)

    def predict(self) -> tuple[float, float]:
        self.s[0] += self.s[2]
        self.s[1] += self.s[3]
        return float(self.s[0]), float(self.s[1])

    def update(self, x: float, y: float, gain: float = 0.7) -> None:
        dx, dy = x - self.s[0], y - self.s[1]
        self.s[0] += gain * dx
        self.s[1] += gain * dy
        self.s[2] += 0.5 * dx
        self.s[3] += 0.5 * dy


def link(per_frame: Sequence[list[Candidate]]) -> list[BallObservation]:
    """Turn per-frame candidates into one ball track (only frames where a track exists)."""
    out: list[BallObservation] = []
    kal: _Kalman | None = None
    misses = 0
    pending: list[tuple[int, Candidate]] = []  # candidate chain while no track is active
    for f, cands in enumerate(per_frame):
        if kal is not None:
            px, py = kal.predict()
            best = min(cands, key=lambda c: np.hypot(c.x - px, c.y - py), default=None)
            if best is not None and np.hypot(best.x - px, best.y - py) <= GATE_PX:
                kal.update(best.x, best.y)
                out.append(BallObservation(f, float(kal.s[0]), float(kal.s[1]), True))
                misses = 0
            else:
                misses += 1
                if misses > MAX_MISSES:
                    kal = None
                    pending = []
                else:
                    out.append(BallObservation(f, px, py, False))
            continue
        # No track: extend the candidate chain or restart it.
        if pending:
            pf, pc = pending[-1]
            gap = f - pf
            near = [c for c in cands if np.hypot(c.x - pc.x, c.y - pc.y) <= GATE_PX * gap]
            if near and gap <= 2:
                nearest = min(near, key=lambda c: np.hypot(c.x - pc.x, c.y - pc.y))
                pending.append((f, nearest))
            else:
                pending = [(f, c) for c in cands[:1]] if cands else []
        elif cands:
            pending = [(f, cands[0])]
        if len(pending) >= INIT_HITS:
            (f0, c0), (f1, c1) = pending[-2], pending[-1]
            vx, vy = (c1.x - c0.x) / (f1 - f0), (c1.y - c0.y) / (f1 - f0)
            kal = _Kalman(c1.x, c1.y, vx, vy)
            misses = 0
            for pf, pc in pending:
                out.append(BallObservation(pf, pc.x, pc.y, True))
            pending = []
    return out


def to_gray(frame: Image) -> Image:
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    blurred = np.asarray(cv2.GaussianBlur(gray, (3, 3), 0), dtype=np.uint8)
    return blurred


class ClassicalBallTracker:
    """Three-frame difference candidates linked with a Kalman filter."""

    def track(
        self, frames: Sequence[Image], progress: Callable[[int, int], None] | None = None
    ) -> list[BallObservation]:
        gray = [to_gray(f) for f in frames]
        per_frame: list[list[Candidate]] = [[] for _ in gray]
        for i in range(1, len(gray) - 1):
            per_frame[i] = find_candidates(gray[i - 1], gray[i], gray[i + 1])
            if progress is not None and i % 30 == 0:
                progress(i, len(gray))
        return link(per_frame)
