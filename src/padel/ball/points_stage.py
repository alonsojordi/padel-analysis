"""Ball tracking only inside the points (B1).

Following the ball over a whole match is too slow, and nothing between points needs it. This
stage tracks the ball only in the stretches of play (reviewed points if there is a review, else
the detected ones, plus a margin), in short pieces so memory stays small, and saves after each
piece so a cut loses at most one piece. The result is ``ball_points.json`` in the match folder.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from padel.ball.classical import BallTracker
from padel.video.frames import VideoSource

BALL_POINTS_FILE = "ball_points.json"
MARGIN_S = 2.0  # extra seconds before and after each point
PIECE_S = 15.0  # longest stretch held in memory at once
MIN_PIECE_S = 1.0
VERSION = 1


@dataclass(frozen=True)
class Spot:
    """Ball position at time ``t`` (seconds in the video), image pixels."""

    t: float
    x: float
    y: float


@dataclass(frozen=True)
class Piece:
    start: float
    end: float


def plan_pieces(
    points: list[tuple[float, float]], duration: float, margin: float = MARGIN_S
) -> list[Piece]:
    """Merge the padded points into stretches and cut them into pieces of at most ``PIECE_S``."""
    spans = sorted((max(a - margin, 0.0), min(b + margin, duration)) for a, b in points if b > a)
    merged: list[list[float]] = []
    for a, b in spans:
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    pieces: list[Piece] = []
    for a, b in merged:
        n = max(int(np.ceil((b - a) / PIECE_S)), 1)
        step = (b - a) / n
        pieces += [Piece(a + i * step, a + (i + 1) * step) for i in range(n)]
    return [p for p in pieces if p.end - p.start >= MIN_PIECE_S]


def signature(pieces: list[Piece], fps: float, model: str) -> str:
    return json.dumps(
        {"v": VERSION, "fps": fps, "model": model, "pieces": [[p.start, p.end] for p in pieces]}
    )


def load_ball_points(match_dir: Path) -> dict[str, object] | None:
    path = match_dir / BALL_POINTS_FILE
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def estimate_seconds(pieces: list[Piece], fps: float, seconds_per_frame: float) -> float:
    return sum(p.end - p.start for p in pieces) * fps * seconds_per_frame


def track_points(
    match_dir: Path,
    video: VideoSource,
    points: list[tuple[float, float]],
    tracker: BallTracker,
    fps: float,
    model: str,
    progress: Callable[[int, int], None] | None = None,
) -> dict[str, object]:
    """Track the ball in every piece; reuse the pieces already saved with the same settings."""
    pieces = plan_pieces(points, video.duration)
    sig = signature(pieces, fps, model)
    saved = load_ball_points(match_dir)
    done: dict[int, list[dict[str, float]]] = {}
    if saved is not None and saved.get("signature") == sig:
        raw = saved.get("pieces_done", {})
        if isinstance(raw, dict):
            done = {int(k): v for k, v in raw.items()}
    total = sum(int((p.end - p.start) * fps) for p in pieces) or 1
    finished = sum(int((pieces[i].end - pieces[i].start) * fps) for i in done)
    for i, piece in enumerate(pieces):
        if i in done:
            continue
        frames = [
            np.asarray(f, dtype=np.uint8)
            for _, f in video.window(piece.start, piece.end - piece.start, fps)
        ]
        base = finished

        def inner(d: int, _t: int, base: int = base) -> None:
            if progress is not None:
                progress(min(base + d, total), total)

        obs = tracker.track(frames, inner)
        done[i] = [
            {"t": round(piece.start + o.frame / fps, 3), "x": round(o.x, 1), "y": round(o.y, 1)}
            for o in obs
            if o.seen
        ]
        finished += int((piece.end - piece.start) * fps)
        _write(match_dir, sig, pieces, fps, model, done)
    if progress is not None:
        progress(total, total)
    _write(match_dir, sig, pieces, fps, model, done)
    return load_ball_points(match_dir) or {}


def _write(
    match_dir: Path,
    sig: str,
    pieces: list[Piece],
    fps: float,
    model: str,
    done: dict[int, list[dict[str, float]]],
) -> None:
    data = {
        "signature": sig,
        "fps": fps,
        "model": model,
        "pieces": [asdict(p) for p in pieces],
        "pieces_done": {str(k): v for k, v in done.items()},
        "complete": len(done) == len(pieces),
    }
    tmp = match_dir / (BALL_POINTS_FILE + ".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    tmp.replace(match_dir / BALL_POINTS_FILE)
