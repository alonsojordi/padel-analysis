"""Automatic colour models of the four players and the tracker that uses them."""

from __future__ import annotations

import numpy as np

from padel.players.appearance import PART_SIZE, distance
from padel.players.identity import Candidate, track_players
from padel.players.lookmodel import build_look_models


def look(n: int) -> tuple[float, ...]:
    """A made-up colour: one hue bin for the torso and another for the legs."""
    torso = [0.0] * PART_SIZE
    legs = [0.0] * PART_SIZE
    torso[n % PART_SIZE] = 1.0
    legs[(2 * n + 3) % PART_SIZE] = 1.0
    return (*torso, *legs)


def cand(x: float, y: float, n: int) -> Candidate:
    return Candidate(x=x, y=y, score=0.9, box=(x, y, x + 1, y + 2), look=look(n))


def match(rng: np.random.Generator, samples: int = 400) -> list[list[Candidate]]:
    """Four wandering players (looks 0-3) and a spectator who never moves (look 7)."""
    base = np.array([(2.5, 4.0), (7.5, 4.0), (2.5, 16.0), (7.5, 16.0)])
    pos = base.copy()
    out = []
    for _ in range(samples):
        pos = np.clip(pos + rng.normal(0, 0.8, pos.shape) + 0.1 * (base - pos), 0.3, [9.7, 19.7])
        # keep partners apart so they are always isolated
        out.append(
            [cand(float(x), float(y), n) for n, (x, y) in enumerate(pos)] + [cand(9.9, 9.0, 7)]
        )
    return out


def test_models_pick_the_four_moving_players_not_the_spectator() -> None:
    models = build_look_models(match(np.random.default_rng(1)))
    assert models is not None
    assert sorted(models) == ["J1", "J2", "J3", "J4"]
    for n, pid in enumerate(("J1", "J2", "J3", "J4")):
        assert distance(models[pid], look(n)) < 0.1  # named by first position: 0..3 in order
    assert all(distance(m, look(7)) > 0.5 for m in models.values())


def test_models_need_enough_data() -> None:
    assert build_look_models([[cand(3, 3, 0)]]) is None


def test_tracker_with_models_ignores_spectator_and_survives_side_change() -> None:
    rng = np.random.default_rng(2)
    samples = match(rng)
    models = build_look_models(samples)
    assert models is not None
    timeline = [(k * 0.2, c) for k, c in enumerate(samples)]
    # long pause with nobody on court, then everybody comes back on the other side
    end = timeline[-1][0]
    for k in range(1, 80):
        timeline.append((end + k * 0.2, []))
    end = timeline[-1][0]
    for k in range(1, 20):
        timeline.append(
            (
                end + k * 0.2,
                [
                    cand(2.5, 16.0, 0),
                    cand(7.5, 16.0, 1),
                    cand(2.5, 4.0, 2),
                    cand(7.5, 4.0, 3),
                    cand(9.9, 9.0, 7),
                ],
            )
        )
    result = track_players(timeline, models)
    last = {p.player_id: p for p in result.frames[-1].players}
    assert last["J1"].y is not None and last["J1"].y > 10  # J1 followed its colours to the far side
    assert last["J3"].y is not None and last["J3"].y < 10
    # the spectator is never labelled as a player
    for frame in result.frames:
        for p in frame.players:
            assert not (
                p.state == "seen" and p.x is not None and p.x > 9.8 and 8.5 < (p.y or 0) < 9.5
            )
