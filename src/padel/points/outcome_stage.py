"""Stage ``resultado``: follow the ball in the last seconds of each point (T-145).

Slow (the ball tracker runs on every frame of the tail of every point), so it saves after each
point and a rerun skips the points already done.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import cv2
import numpy as np

from padel.ball.classical import BallTracker, Image
from padel.ball.stage import read_segment, sample_frame
from padel.court.homography import Homography
from padel.court.stabilise import CameraMotion
from padel.metrics.physical import find_pairs
from padel.metrics.positions import Positions
from padel.players.identity import PLAYER_IDS
from padel.points.outcome import (
    AFTER_S,
    TAIL_S,
    Outcome,
    decide,
    find_bounces,
    find_kinks,
    hitter_side,
    load_outcomes,
    outcome_row,
    save_outcomes,
    team_on_side,
)
from padel.points.segment import Point
from padel.video.frames import VideoSource

CHECK_DIR = "outcome_check"
TRACKS_DIR = "outcome_tracks"  # ball track of each point, so rules can be rerun without video


def run_outcomes(
    match_dir: Path,
    video: VideoSource,
    fps: float,
    homography: Homography,
    motion: CameraMotion | None,
    points: list[Point],
    pos: Positions,
    hits: np.ndarray,
    tracker: BallTracker,
    progress: Callable[[int, int], None] | None = None,
    only: set[int] | None = None,
) -> list[dict[str, object]]:
    rows = [r for r in (load_outcomes(match_dir) or []) if isinstance(r.get("point"), int)]
    done = {int(str(r["point"])) for r in rows}
    pairs = find_pairs(pos)
    ids = tuple(PLAYER_IDS)
    check = match_dir / CHECK_DIR
    check.mkdir(exist_ok=True)
    tracks_dir = match_dir / TRACKS_DIR
    tracks_dir.mkdir(exist_ok=True)
    for k, p in enumerate(points, 1):
        if progress:
            progress(k - 1, len(points))
        if k in done or (only is not None and k not in only):
            continue
        start = max(p.end - TAIL_S, p.start)
        frames: list[Image] = []
        cache = tracks_dir / f"punto_{k:03d}.npz"
        if cache.is_file():
            data = np.load(cache)
            t, xs, ys = data["t"], data["x"], data["y"]
        else:
            frames, fps = read_segment(video, start, p.end + AFTER_S - start, fps)
            seen = [o for o in tracker.track(frames) if o.seen]
            t = np.array([start + o.frame / fps for o in seen])
            xs = np.array([o.x for o in seen])
            ys = np.array([o.y for o in seen])
            np.savez(cache, t=t, x=xs, y=ys)
        if len(t) and motion is not None:
            fixed = np.array(
                [
                    motion.correct(float(tt), np.array([[x, y]]))[0]
                    for tt, x, y in zip(t, xs, ys, strict=True)
                ]
            )
            cx_img, cy_img = fixed[:, 0], fixed[:, 1]
        else:
            cx_img, cy_img = xs, ys
        local_hits = hits[(hits >= start) & (hits <= p.end + AFTER_S)]
        bounces = find_bounces(t, cx_img, cy_img, local_hits) if len(t) else []
        court = []
        for b in bounces:
            cx, cy = homography.to_court([(b.x, b.y)])[0]
            court.append((b.t, float(cx), float(cy)))
        point_hits = hits[(hits >= p.start - 1.0) & (hits <= p.end + AFTER_S)]
        kinks = (
            find_kinks(t, cx_img, cy_img, [b.t for b in bounces] + list(local_hits))
            if len(t)
            else []
        )
        hitter = None
        if len(point_hits) and len(t):
            hit_t = float(point_hits.max())
            k_ball = int(np.argmin(np.abs(t - hit_t)))
            if abs(t[k_ball] - hit_t) < 0.3:
                gy = float(homography.to_court([(cx_img[k_ball], cy_img[k_ball])])[0][1])
                hitter = hitter_side(pos.t, pos.y, hit_t, gy)
        outcome = decide(
            court, point_hits, p.end, len(t), kinks=kinks, hitter=hitter, point_start=p.start
        )
        winner = None
        if outcome.loser is not None:
            team = team_on_side(pos.t, pos.y, pairs, ids, start, p.end, near=outcome.loser == "far")
            winner = "-".join(team) if team else None
            if winner is None:
                outcome = Outcome(
                    None,
                    "no sé qué pareja está en cada lado",
                    0.0,
                    outcome.bounce_t,
                    outcome.court_x,
                    outcome.court_y,
                )
        rows.append(outcome_row(k, p.start, p.end, outcome, winner))
        if bounces and frames:
            last = bounces[-1]
            idx = min(max(round((last.t - start) * fps), 0), len(frames) - 1)
            img = sample_frame(frames[idx], (last.x, last.y))
            cv2.imwrite(str(check / f"punto_{k:03d}.jpg"), img)
        rows.sort(key=lambda r: int(str(r["point"])))
        save_outcomes(match_dir, rows)
    if progress:
        progress(len(points), len(points))
    return rows
