"""Where the play is, from the audio alone (T-82), so detection can skip the rest.

Hits come in bursts during play and stop during the warm-up, the breaks at a change of ends and
any long pause. Finding them takes seconds, so they decide which parts of the video the (slow)
player detector looks at. A margin is kept around each burst so the players are already being
followed when the play starts and identities are not lost.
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
MIN_HITS = 3  # fewer hits than this in a stretch: a stray sound, not play


def play_windows(
    hits: FloatArray,
    duration: float,
    max_gap: float = MAX_GAP_S,
    margin: float = MARGIN_S,
    min_hits: int = MIN_HITS,
) -> Windows:
    """Time intervals ``(start, end)`` to analyse, sorted and not overlapping."""
    times = np.sort(np.asarray(hits, dtype=np.float64))
    groups: list[list[float]] = []
    for t in times:
        if groups and t - groups[-1][-1] <= max_gap:
            groups[-1].append(float(t))
        else:
            groups.append([float(t)])
    spans = [
        (max(g[0] - margin, 0.0), min(g[-1] + margin, duration))
        for g in groups
        if len(g) >= min_hits
    ]
    merged: Windows = []
    for start, end in spans:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        elif end > start:
            merged.append((start, end))
    return merged


def covered(windows: Windows, duration: float) -> float:
    """Share of the video inside the windows (0 to 1)."""
    if duration <= 0:
        return 0.0
    return min(sum(end - start for start, end in windows) / duration, 1.0)


def windows_digest(windows: Windows) -> str:
    text = json.dumps([[round(a, 2), round(b, 2)] for a, b in windows])
    return hashlib.sha256(text.encode()).hexdigest()[:16]
