"""Automatic colour models of the four players and the tracker that uses them."""

from __future__ import annotations

import numpy as np
import pytest

from padel.players import lookmodel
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


def test_tracklets_keep_labels_when_partners_swap_places() -> None:
    from padel.players.tracklets import track_with_models

    rng = np.random.default_rng(5)
    models = build_look_models(match(rng))
    assert models is not None
    samples = []
    for k in range(120):  # J1 and J2 walk towards each other, pass, and keep going
        t = k * 0.2
        a = 2.5 + 5.0 * (k / 119)
        b = 7.5 - 5.0 * (k / 119)
        samples.append(
            (t, [cand(a, 4.0, 0), cand(b, 4.3, 1), cand(2.5, 16.0, 2), cand(7.5, 16.0, 3)])
        )
    result = track_with_models(samples, models)
    last = {p.player_id: p for p in result.frames[-1].players}
    assert last["J1"].state == "seen" and last["J1"].x is not None and last["J1"].x > 6.5
    assert last["J2"].state == "seen" and last["J2"].x is not None and last["J2"].x < 3.5
    early = {p.player_id: p for p in result.frames[2].players}
    assert early["J1"].x is not None and early["J1"].x < 4


def test_tracklets_leave_spectators_unlabelled() -> None:
    from padel.players.tracklets import track_with_models

    rng = np.random.default_rng(6)
    models = build_look_models(match(rng))
    assert models is not None
    samples = [
        (k * 0.2, [cand(2.5, 4.0, 0), cand(7.5, 4.0, 1), cand(2.5, 16.0, 2), cand(9.9, 9.0, 7)])
        for k in range(60)
    ]
    result = track_with_models(samples, models)
    for frame in result.frames:
        for p in frame.players:
            assert not (p.state == "seen" and p.x is not None and p.x > 9.0)
    assert result.frames[-1].players[3].state != "seen"  # J4 is absent


def test_motionless_tracklet_is_not_a_player() -> None:
    from padel.players.tracklets import build_tracklets, is_motionless

    still = [(k * 0.2, [cand(9.9, 9.0, 7)]) for k in range(80)]
    walker = [(k * 0.2, [cand(2.0 + 0.1 * k, 5.0, 0)]) for k in range(80)]
    assert is_motionless(build_tracklets(still)[0])
    assert not is_motionless(build_tracklets(walker)[0])


def test_refine_models_separates_mixed_colours() -> None:
    from padel.players.appearance import mean_look
    from padel.players.tracklets import assign_identities, build_tracklets, refine_models

    samples = []
    for k in range(100):  # two players on court at once, always apart: they are different people
        samples.append((k * 0.2, [cand(2.0 + 0.05 * k, 4.0, 0), cand(8.0 - 0.05 * k, 4.0, 1)]))
    tracklets = build_tracklets(samples)
    blurred = mean_look([look(0), look(1)])
    models = {"J1": blurred, "J2": blurred, "J3": look(2), "J4": look(3)}
    refined = refine_models(tracklets, models)
    owner = assign_identities(tracklets, refined)
    long_ones = [k for k, t in enumerate(tracklets) if len(t.members) >= 40]
    assert len(long_ones) == 2
    assert owner[long_ones[0]] != owner[long_ones[1]]  # alive together: different people
    assert distance(refined["J1"], refined["J2"]) > 0.9  # models are now well separated


def test_models_learn_from_large_boxes_and_name_by_pair(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lookmodel, "BIG_BOX", 0.5)
    monkeypatch.setattr(lookmodel, "PAIR_NAMING", 1.0)
    """Far boxes are small and their colours polluted; the near ones decide the models."""
    rng = np.random.default_rng(3)
    near = np.array([(2.5, 4.0), (7.5, 4.0)])
    far = np.array([(2.5, 16.0), (7.5, 16.0)])
    samples = []
    for k in range(400):
        first = k < 200
        pair_a, pair_b = (0, 1), (2, 3)
        near_ids, far_ids = (pair_a, pair_b) if first else (pair_b, pair_a)
        jitter = rng.normal(0, 0.8, (2, 2))
        row = []
        for (x, y), n in zip(np.clip(near + jitter, 0.3, 9.7), near_ids, strict=True):
            c = cand(float(x), float(min(y, 8.0)), n)
            row.append(c.model_copy(update={"box": (x, y, x + 1, y + 3.0)}))
        for (x, y), n in zip(np.clip(far + jitter, 0.3, 9.7), far_ids, strict=True):
            c = cand(float(x), float(max(y, 12.0)), 9 + n)  # polluted colour
            row.append(c.model_copy(update={"box": (x, y, x + 0.4, y + 1.0)}))
        samples.append(row)
    models = build_look_models(samples)
    assert models is not None
    for n, pid in enumerate(("J1", "J2", "J3", "J4")):
        assert distance(models[pid], look(n)) < 0.1


def test_ensemble_finds_the_same_four_players(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lookmodel, "ENSEMBLE", 1.0)
    monkeypatch.setattr(lookmodel, "STARTS", 3.0)
    models = build_look_models(match(np.random.default_rng(1)))
    assert models is not None
    for n, pid in enumerate(("J1", "J2", "J3", "J4")):
        assert distance(models[pid], look(n)) < 0.1
    assert all(distance(m, look(7)) > 0.5 for m in models.values())


def test_position_prior_keeps_alike_partners_apart_between_points(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Partners in identical clothes: J1 stays on one side at every point."""
    from padel.players import tracklets

    same = look(0)
    models = {"J1": same, "J2": same, "J3": look(2), "J4": look(3)}
    samples = []
    t = 0.0
    for point in range(4):
        for k in range(40):
            # right partner leaves the frame early in odd points so lengths differ
            right_here = point % 2 == 0 or k < 20
            row = [cand(2.5, 4.0, 0), cand(2.5, 16.0, 2), cand(7.5, 16.0, 3)]
            if right_here:
                row.insert(0, cand(7.5, 4.0, 0))
            samples.append((t, row))
            t += 0.2
        t += 6.0  # pause between points
    monkeypatch.setattr(tracklets, "POSITION_WEIGHT", 0.1)
    result = tracklets.track_with_models(samples, models)
    lefts = [
        p.x
        for f in result.frames
        for p in f.players
        if p.player_id == "J1" and p.state == "seen" and p.x is not None
    ]
    assert lefts and (all(x < 5 for x in lefts) or all(x > 5 for x in lefts))  # one side only
