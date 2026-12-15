"""Stage ``shots`` (B2): hits inside each point, with who hit them. Writes ``shots.json``."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

import numpy as np

from padel.ball.points_stage import load_ball_points
from padel.court.homography import Homography
from padel.metrics.positions import Positions
from padel.points.audio import hit_times, read_wav
from padel.shots.detect import Shot, direction_changes, find_shots

SHOTS_FILE = "shots.json"


def ball_spots(match_dir: Path) -> list[tuple[float, float, float]]:
    """All ball positions (t, x, y) found by ``padel bola-puntos``; empty if it was not run."""
    data = load_ball_points(match_dir)
    done = data.get("pieces_done") if data else None
    if not isinstance(done, dict):
        return []
    return [(float(s["t"]), float(s["x"]), float(s["y"])) for piece in done.values() for s in piece]


def run_shots(
    match_dir: Path,
    points: list[tuple[float, float]],
    wav: Path | None,
    pos: Positions,
    homography: Homography,
) -> dict[str, object]:
    spots = ball_spots(match_dir)
    hits = np.zeros(0)
    if wav is not None and wav.is_file():
        samples, rate = read_wav(wav)
        hits = hit_times(samples, rate)
    turns = direction_changes(spots)

    def to_court(x: float, y: float) -> tuple[float, float]:
        cx, cy = homography.to_court([(x, y)])[0]
        return float(cx), float(cy)

    out: list[dict[str, object]] = []
    for n, (a, b) in enumerate(points, 1):
        near = [s for s in spots if a - 0.5 <= s[0] <= b + 0.5]
        shots = find_shots(
            hits, [t for t in turns if a <= t.t <= b], near, to_court if spots else None,
            pos.t, pos.x, pos.y, a, b,
        )  # fmt: skip
        out.append({"point": n, "start": a, "end": b, "shots": [asdict(s) for s in shots]})
    result: dict[str, object] = {
        "has_ball": bool(spots),
        "has_audio": len(hits) > 0,
        "points": out,
    }
    (match_dir / SHOTS_FILE).write_text(json.dumps(result), encoding="utf-8")
    return result


def summary(result: dict[str, object]) -> dict[str, float]:
    """A few numbers to judge a run: shots per point and how many are doubtful or sound-only."""
    pts = result.get("points", [])
    shots: list[Shot] = []
    if isinstance(pts, list):
        for p in pts:
            shots += [Shot(**s) for s in p["shots"]]
    n = len(shots)
    return {
        "points": float(len(pts)) if isinstance(pts, list) else 0.0,
        "shots": float(n),
        "per_point": n / len(pts) if isinstance(pts, list) and pts else 0.0,
        "doubtful": sum(s.doubtful for s in shots) / n if n else 0.0,
        "with_ball": sum(s.source != "audio" for s in shots) / n if n else 0.0,
    }
