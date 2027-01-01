"""Stage ``points``: find where each point (rally) starts and ends (T-40).

There is no ball yet, so the only clue is how the four players move. During a rally they keep
moving; between points they walk slowly or stand. The detector looks at the *typical* speed of the
four players (the median, so one player running for a lost ball does not decide) and finds the
stretches that are clearly more active than the breaks around them.
"""

from __future__ import annotations

import json
import warnings
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import numpy.typing as npt

from padel.metrics.positions import Positions

FloatArray = npt.NDArray[np.float64]

POINTS_FILE = "points.json"
SMOOTH_S = 1.0  # window for the activity curve
START_MPS = 1.1  # active above this (median speed of the four players)
STOP_MPS = 0.7  # calm below this
START_HOLD_S = 1.0
STOP_HOLD_S = 2.5
MIN_POINT_S = 3.0
MAX_POINT_S = 60.0
MIN_PLAYERS_SEEN = 3
TYPICAL_MIN_S = 4.0  # typical point length range, used for confidence
TYPICAL_MAX_S = 40.0
MAX_HIT_GAP_S = 4.0  # silence that ends a point
MIN_HITS = 3
TAIL_S = 1.0  # the ball is still alive a moment after the last hit
START_PAD_S = 0.0  # the serve starts a little before its first hit (toss, bounce)


@dataclass(frozen=True)
class Point:
    start: float
    end: float
    confidence: float  # 0 to 1; low ones are for manual review
    activity: float  # mean activity inside, m/s


def clock(seconds: float) -> str:
    """``m:ss.s`` with the rounding applied before splitting (never ``10:60.0``)."""
    tenths = round(seconds * 10)
    return f"{tenths // 600}:{(tenths % 600) / 10:04.1f}"


def activity_curve(pos: Positions) -> FloatArray:
    """Median speed of the players seen at each sample (m/s); NaN where fewer than 3 are seen."""
    n = len(pos.t)
    dt = np.maximum(np.diff(pos.t, prepend=pos.t[0] - pos.step), 1e-3)
    speed = np.full((4, n), np.nan)
    speed[:, 1:] = np.hypot(np.diff(pos.x, axis=1), np.diff(pos.y, axis=1)) / dt[1:]
    speed[speed > 8.0] = np.nan
    seen = (~np.isnan(speed)).sum(axis=0)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        med = np.nanmedian(speed, axis=0)
    med[seen < MIN_PLAYERS_SEEN] = np.nan
    result: FloatArray = med
    return result


def _smooth(values: FloatArray, window: int) -> FloatArray:
    out = np.full_like(values, np.nan)
    half = window // 2
    for i in range(len(values)):
        w = values[max(i - half, 0) : i + half + 1]
        w = w[~np.isnan(w)]
        if len(w):
            out[i] = float(np.mean(w))
    return out


def smooth_activity(pos: Positions) -> FloatArray:
    return _smooth(activity_curve(pos), max(round(SMOOTH_S / pos.step), 1))


def find_points(pos: Positions, hits: FloatArray | None = None) -> list[Point]:
    """Points from the hits when the audio is available, else from the movement alone."""
    if hits is not None and len(hits) >= MIN_HITS:
        return points_from_hits(pos, hits)
    return points_from_movement(pos)


def points_from_hits(pos: Positions, hits: FloatArray) -> list[Point]:
    """Group hits that follow each other closely; a long silence ends the point."""
    act = smooth_activity(pos)
    groups: list[list[float]] = [[float(hits[0])]]
    for t in hits[1:]:
        if t - groups[-1][-1] <= MAX_HIT_GAP_S:
            groups[-1].append(float(t))
        else:
            groups.append([float(t)])
    points: list[Point] = []
    for g in groups:
        if len(g) < MIN_HITS:
            continue
        start, end = max(g[0] - START_PAD_S, 0.0), g[-1] + TAIL_S
        length = end - start
        if length < MIN_POINT_S or length > MAX_POINT_S:
            continue
        density = len(g) / length  # hits per second
        audio = float(np.clip(len(g) / 6.0, 0.0, 1.0) * np.clip(density / 0.5, 0.0, 1.0))
        a = np.searchsorted(pos.t, start)
        b = np.searchsorted(pos.t, end)
        inside = act[a:b]
        inside = inside[~np.isnan(inside)]
        around = np.concatenate([act[max(a - 60, 0) : max(a - 10, 0)], act[b + 10 : b + 60]])
        around = around[~np.isnan(around)]
        move = 0.5
        if len(inside) and len(around):
            move = float(np.clip((inside.mean() - around.mean()) / max(inside.mean(), 1e-3), 0, 1))
        points.append(
            Point(
                start=start,
                end=end,
                confidence=round(0.7 * audio + 0.3 * move, 2),
                activity=float(inside.mean()) if len(inside) else 0.0,
            )
        )
    return points


def points_from_movement(pos: Positions) -> list[Point]:
    step = pos.step
    act = smooth_activity(pos)
    start_n = max(round(START_HOLD_S / step), 1)
    stop_n = max(round(STOP_HOLD_S / step), 1)
    spans: list[tuple[int, int]] = []
    i, n = 0, len(act)
    while i < n:
        window = act[i : i + start_n]
        if len(window) == start_n and np.all(window > START_MPS):
            j = i + start_n
            calm = 0
            last_active = j - 1
            while j < n:
                v = act[j]
                if np.isnan(v) or v < STOP_MPS:
                    calm += 1
                    if calm >= stop_n:
                        break
                else:
                    calm = 0
                    last_active = j
                j += 1
            spans.append((i, last_active))
            i = j
        else:
            i += 1
    return _score(pos, act, spans)


def _score(pos: Positions, act: FloatArray, spans: list[tuple[int, int]]) -> list[Point]:
    points: list[Point] = []
    for a, b in spans:
        start, end = float(pos.t[a]), float(pos.t[b])
        length = end - start
        if length < MIN_POINT_S or length > MAX_POINT_S:
            continue
        inside = act[a : b + 1]
        inside = inside[~np.isnan(inside)]
        around = np.concatenate(
            [act[max(a - 40, 0) : max(a - 5, 0)], act[min(b + 5, len(act)) : b + 40]]
        )
        around = around[~np.isnan(around)]
        mean_in = float(inside.mean()) if len(inside) else 0.0
        mean_out = float(around.mean()) if len(around) else mean_in
        contrast = float(np.clip((mean_in - mean_out) / max(mean_in, 1e-3), 0.0, 1.0))
        plausible = 1.0 if TYPICAL_MIN_S <= length <= TYPICAL_MAX_S else 0.5
        points.append(
            Point(start=start, end=end, confidence=round(contrast * plausible, 2), activity=mean_in)
        )
    return points


def save_points(match_dir: Path, points: list[Point]) -> Path:
    path = match_dir / POINTS_FILE
    path.write_text(json.dumps([asdict(p) for p in points], indent=2), encoding="utf-8")
    return path


def load_points(match_dir: Path) -> list[Point] | None:
    path = match_dir / POINTS_FILE
    if not path.is_file():
        return None
    return [Point(**d) for d in json.loads(path.read_text(encoding="utf-8"))]
