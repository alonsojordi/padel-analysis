"""Synthetic tests for the classical ball baseline."""

from __future__ import annotations

import cv2
import numpy as np

from padel.ball.classical import (
    Candidate,
    ClassicalBallTracker,
    find_candidates,
    link,
    to_gray,
)


def _frames(positions: list[tuple[float, float] | None], seed: int = 0) -> list[np.ndarray]:
    rng = np.random.default_rng(seed)
    base = np.full((120, 200, 3), 90, np.uint8)
    out = []
    for pos in positions:
        f = base.copy()
        f = np.clip(f.astype(int) + rng.integers(-3, 4, f.shape), 0, 255).astype(np.uint8)
        if pos is not None:
            cv2.circle(f, (round(pos[0]), round(pos[1])), 3, (240, 240, 240), -1)
        out.append(f)
    return out


def test_candidate_found_at_ball_position() -> None:
    frames = _frames([(40, 60), (50, 60), (60, 60)])
    g = [to_gray(f) for f in frames]
    cands = find_candidates(g[0], g[1], g[2])
    assert len(cands) == 1
    assert abs(cands[0].x - 50) < 2 and abs(cands[0].y - 60) < 2


def test_large_moving_blob_is_not_a_candidate() -> None:
    frames = _frames([None, None, None])
    for i, f in enumerate(frames):
        cv2.rectangle(f, (20 + 5 * i, 20), (60 + 5 * i, 100), (255, 255, 255), -1)
    g = [to_gray(f) for f in frames]
    assert find_candidates(g[0], g[1], g[2]) == []


def test_tracker_follows_a_ball_and_bridges_a_gap() -> None:
    positions: list[tuple[float, float] | None] = [(10 + 6 * i, 50 + i) for i in range(25)]
    positions[12] = None  # ball hidden for one frame
    obs = ClassicalBallTracker().track(_frames(positions))
    seen = {o.frame for o in obs if o.seen}
    assert len(seen) >= 18
    mid = next(o for o in obs if o.frame == 12)
    assert not mid.seen
    assert abs(mid.x - 82) < 8


def test_link_ignores_isolated_noise() -> None:
    per_frame = [[Candidate(10.0 + 90 * (i % 2), 10.0, 20.0)] for i in range(20)]
    assert link(per_frame) == []
