"""Stage ``project``: clean player positions in metres (T-30).

Starts from the identity tracks (court coordinates already), drops impossible jumps, fills short
gaps and smooths. The far half of the court is seen from a low camera, so one pixel there is
0.2-0.4 m: it gets a longer smoothing window and is flagged as less precise.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

import numpy as np
import numpy.typing as npt

from padel.players.identity import PLAYER_IDS
from padel.players.track_stage import Tracks

FloatArray = npt.NDArray[np.float64]
BoolArray = npt.NDArray[np.bool_]

POSITIONS_FILE = "positions.npz"
MAX_SPEED_MPS = 8.0  # faster than any player: a detection jump, not movement
MAX_FILL_S = 1.0  # fill gaps up to this long
WINDOW_NEAR_S = 0.5  # smoothing window; what the v0 used (5 samples at 10 fps)
WINDOW_FAR_S = 0.9  # longer for the far half: less precise (9 samples at 10 fps)
NET_Y = 10.0
OWN_HALF_WINDOW_S = 15.0


@dataclass(frozen=True)
class Positions:
    """Smoothed positions of the four players: arrays of shape (4, samples), NaN = unknown."""

    t: FloatArray
    x: FloatArray
    y: FloatArray
    play: BoolArray  # sample inside a play segment

    @property
    def step(self) -> float:
        """Median time between samples, seconds."""
        return float(np.median(np.diff(self.t))) if len(self.t) > 1 else 0.2


def savgol_weights(window: int, order: int = 2) -> FloatArray:
    """Weights of a Savitzky-Golay smoother (value at the window centre)."""
    half = window // 2
    grid = np.arange(-half, half + 1, dtype=np.float64)
    vander = np.vander(grid, order + 1, increasing=True)
    weights: FloatArray = np.linalg.pinv(vander)[0]
    return weights


def odd_window(seconds: float, step: float) -> int:
    """Samples covering ``seconds`` at one sample every ``step`` s, odd (centred window)."""
    n = max(round(seconds / step), 1)
    return n if n % 2 == 1 else n + 1


def smooth_run(values: FloatArray, window: int) -> FloatArray:
    """Smooth one uninterrupted run; short runs fall back to a smaller odd window."""
    n = len(values)
    window = min(window, n if n % 2 == 1 else n - 1)
    if window < 3:
        return values.copy()
    weights = savgol_weights(window)
    half = window // 2
    padded = np.pad(values, half, mode="edge")
    out: FloatArray = np.convolve(padded, weights[::-1], mode="valid")
    return out


def _runs(valid: BoolArray) -> list[tuple[int, int]]:
    """Start/end (exclusive) of each run of True."""
    runs: list[tuple[int, int]] = []
    start = None
    for i, ok in enumerate(valid):
        if ok and start is None:
            start = i
        elif not ok and start is not None:
            runs.append((start, i))
            start = None
    if start is not None:
        runs.append((start, len(valid)))
    return runs


def clean_series(t: FloatArray, x: FloatArray, y: FloatArray) -> tuple[FloatArray, FloatArray]:
    """Remove jumps, fill short gaps, smooth. Inputs may contain NaN."""
    x, y = x.copy(), y.copy()
    # 1. impossible jumps: the later point is the outlier
    last = None
    for i in range(len(t)):
        if np.isnan(x[i]):
            continue
        if last is not None:
            dt = max(t[i] - t[last], 1e-3)
            if np.hypot(x[i] - x[last], y[i] - y[last]) / dt > MAX_SPEED_MPS:
                x[i] = y[i] = np.nan
                continue
        last = i
    # 2. fill short gaps linearly
    known = np.flatnonzero(~np.isnan(x))
    for a, b in pairwise(known):
        if b - a > 1 and t[b] - t[a] <= MAX_FILL_S:
            frac = (t[a + 1 : b] - t[a]) / (t[b] - t[a])
            x[a + 1 : b] = x[a] + frac * (x[b] - x[a])
            y[a + 1 : b] = y[a] + frac * (y[b] - y[a])
    # 3. smooth each run; the far half gets the longer window (in seconds, any sampling rate)
    step = float(np.median(np.diff(t))) if len(t) > 1 else 0.2
    near, far = odd_window(WINDOW_NEAR_S, step), odd_window(WINDOW_FAR_S, step)
    sx, sy = x.copy(), y.copy()
    for lo, hi in _runs(~np.isnan(x)):
        near_x = smooth_run(x[lo:hi], near)
        near_y = smooth_run(y[lo:hi], near)
        far_x = smooth_run(x[lo:hi], far)
        far_y = smooth_run(y[lo:hi], far)
        is_far = near_y > NET_Y
        sx[lo:hi] = np.where(is_far, far_x, near_x)
        sy[lo:hi] = np.where(is_far, far_y, near_y)
    return sx, sy


def build_positions(tracks: Tracks, play_from: float = 0.0) -> Positions:
    """Cleaned positions of J1-J4 over the match (nothing counts before ``play_from``)."""
    frames = tracks.result.frames
    t = np.asarray([f.t for f in frames], dtype=np.float64)
    x = np.full((len(PLAYER_IDS), len(t)), np.nan)
    y = np.full((len(PLAYER_IDS), len(t)), np.nan)
    for k, frame in enumerate(frames):
        for p in frame.players:
            if p.state == "seen" and p.x is not None and p.y is not None:
                i = PLAYER_IDS.index(p.player_id)
                x[i, k], y[i, k] = p.x, p.y
    play = np.zeros(len(t), dtype=bool)
    for seg in tracks.segments:
        play |= (t >= seg.start) & (t <= seg.end)
    play &= t >= play_from
    for i in range(len(PLAYER_IDS)):
        x[i], y[i] = clean_series(t, x[i], y[i])
    x[:, ~play] = np.nan
    y[:, ~play] = np.nan
    return Positions(t=t, x=x, y=y, play=play)


def own_half_far(pos: Positions) -> BoolArray:
    """For each player and sample: is the player's team on the far half at that time?

    Uses the median of ``y`` over +-OWN_HALF_WINDOW_S, so a quick visit to the net does not
    count as a change of sides but a real change of ends does.
    """
    n = len(pos.t)
    out = np.zeros((len(PLAYER_IDS), n), dtype=bool)
    half = round(OWN_HALF_WINDOW_S / pos.step)
    for i in range(len(PLAYER_IDS)):
        y = pos.y[i]
        for k in range(n):
            window = y[max(k - half, 0) : k + half + 1]
            window = window[~np.isnan(window)]
            out[i, k] = bool(len(window)) and float(np.median(window)) > NET_Y
    return out


def save_positions(match_dir: Path, pos: Positions) -> Path:
    path = match_dir / POSITIONS_FILE
    np.savez_compressed(path, t=pos.t, x=pos.x, y=pos.y, play=pos.play)
    return path


def load_positions(match_dir: Path) -> Positions | None:
    path = match_dir / POSITIONS_FILE
    if not path.is_file():
        return None
    data = np.load(path)
    return Positions(t=data["t"], x=data["x"], y=data["y"], play=data["play"])
