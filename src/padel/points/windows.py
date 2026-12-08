"""Where the play is, from the audio alone (T-82), so detection can skip the rest.

Hits are grouped into rally-like bursts exactly as the points stage does (hits less than 4 s
apart, at least 3 of them, 3 to 60 s long). Hits from neighbouring courts or stray noise rarely
form such bursts, so they no longer keep the whole video "in play". Bursts closer than 30 s are
joined; a longer silence (warm-up, change of ends, long pause) is skipped. A margin is kept around
each stretch so the players are already being followed when the play starts. Finding all this
takes seconds, so it decides which parts of the video the (slow) player detector looks at.
"""

from __future__ import annotations

import hashlib
import json

import numpy as np
import numpy.typing as npt

FloatArray = npt.NDArray[np.float64]
Windows = list[tuple[float, float]]

MAX_GAP_S = 30.0  # a silence longer than this is a break (decided with the user)
MARGIN_S = 10.0  # analysed before and after each stretch of play
RALLY_GAP_S = 4.0  # same rule as the points stage (points.segment.MAX_HIT_GAP_S)
RALLY_MIN_HITS = 3
RALLY_MIN_S = 3.0
RALLY_MAX_S = 60.0


def _groups(times: FloatArray, gap: float) -> list[list[float]]:
    groups: list[list[float]] = []
    for t in np.sort(np.asarray(times, dtype=np.float64)):
        if groups and t - groups[-1][-1] <= gap:
            groups[-1].append(float(t))
        else:
            groups.append([float(t)])
    return groups


def rallies(hits: FloatArray) -> list[tuple[float, float]]:
    """Rally-like bursts of hits ``(first hit, last hit)``."""
    out = []
    for g in _groups(hits, RALLY_GAP_S):
        length = g[-1] - g[0] + 1.0  # the ball is alive a moment after the last hit
        if len(g) >= RALLY_MIN_HITS and RALLY_MIN_S <= length <= RALLY_MAX_S:
            out.append((g[0], g[-1]))
    return out


def play_windows(
    hits: FloatArray,
    duration: float,
    max_gap: float = MAX_GAP_S,
    margin: float = MARGIN_S,
) -> Windows:
    """Time intervals ``(start, end)`` to analyse, sorted and not overlapping."""
    merged: Windows = []
    for start, end in rallies(hits):
        lo, hi = max(start - margin, 0.0), min(end + margin, duration)
        if merged and lo - merged[-1][1] <= max_gap - 2 * margin:
            merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
        elif hi > lo:
            merged.append((lo, hi))
    return merged


def covered(windows: Windows, duration: float) -> float:
    """Share of the video inside the windows (0 to 1)."""
    if duration <= 0:
        return 0.0
    return min(sum(end - start for start, end in windows) / duration, 1.0)


def windows_digest(windows: Windows) -> str:
    text = json.dumps([[round(a, 2), round(b, 2)] for a, b in windows])
    return hashlib.sha256(text.encode()).hexdigest()[:16]
