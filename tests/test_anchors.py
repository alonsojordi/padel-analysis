"""Who is who: confirmed identities pin the people standing in the pictures."""

from __future__ import annotations

from pathlib import Path

from padel.players.anchors import (
    Anchor,
    AnchorPlayer,
    anchor_from_answer,
    forced_owners,
    load_anchors,
    save_anchors,
)
from padel.players.appearance import PART_SIZE, Look
from padel.players.identity import Candidate, Frame, PlayerState
from padel.players.tracklets import assign_identities, build_tracklets


def same_look() -> Look:
    torso = [0.0] * PART_SIZE
    torso[0] = 1.0
    return (*torso, *torso)


def cand(x: float, y: float) -> Candidate:
    return Candidate(x=x, y=y, score=0.9, box=(0.0, 0.0, 10.0, 30.0), look=same_look())


def left_of(tracklets: list) -> int:  # type: ignore[type-arg]
    return next(k for k, t in enumerate(tracklets) if t.members[0][1].x < 5)


def test_confirmed_identities_beat_equal_colours() -> None:
    # Two partners who look exactly alike walk apart on the same side: colour cannot decide.
    samples = [(k * 0.2, [cand(2.0 + 0.02 * k, 4.0), cand(8.0 - 0.02 * k, 4.0)]) for k in range(60)]
    tracklets = build_tracklets(samples)
    models = {pid: same_look() for pid in ("J1", "J2", "J3", "J4")}
    anchor = Anchor(
        t=2.0,
        players=[
            AnchorPlayer(player_id="J2", x=2.2, y=4.0),
            AnchorPlayer(player_id="J1", x=7.8, y=4.0),
        ],
    )
    forced = forced_owners(tracklets, [anchor])
    assert assign_identities(tracklets, models)[left_of(tracklets)] != "J2"  # not by luck
    owner = assign_identities(tracklets, models, forced)
    left = left_of(tracklets)
    right = 1 - left
    assert owner[left] == "J2" and owner[right] == "J1"


def test_anchors_roundtrip_and_answer_order(tmp_path: Path) -> None:
    def player(pid: str, x: float) -> PlayerState:
        return PlayerState(
            player_id=pid, state="seen", x=x, y=5.0, box=(x * 100, 0.0, x * 100 + 50, 100.0)
        )

    frame = Frame(t=12.0, players=[player("J1", 7.0), player("J2", 1.0), player("J3", 5.0)])
    anchor = anchor_from_answer(frame, ["J2", "J3", "J1"])  # boxes left to right: x=1, 5, 7
    by_x = {round(p.x): p.player_id for p in anchor.players}
    assert by_x == {1: "J2", 5: "J3", 7: "J1"}
    save_anchors(tmp_path, [anchor])
    assert load_anchors(tmp_path) == [anchor]
    assert load_anchors(tmp_path / "missing") == []


def test_models_from_anchors_learn_each_players_colour() -> None:
    from padel.players.anchors import models_from_anchors
    from padel.players.appearance import PART_SIZE, distance

    def colour(n: int) -> tuple[float, ...]:
        torso = [0.0] * PART_SIZE
        torso[n] = 1.0
        return (*torso, *torso)

    def person(x: float, y: float, n: int) -> Candidate:
        return Candidate(x=x, y=y, score=0.9, box=(0.0, 0.0, 10.0, 30.0), look=colour(n))

    spots = {"J1": (2.0, 3.0), "J2": (8.0, 3.0), "J3": (2.0, 17.0), "J4": (8.0, 17.0)}
    colours = {"J1": 0, "J2": 1, "J3": 2, "J4": 3}
    samples = [(k * 0.2, [person(*spots[pid], colours[pid]) for pid in spots]) for k in range(30)]
    tracklets = build_tracklets(samples)
    anchors = [
        Anchor(
            t=1.0, players=[AnchorPlayer(player_id=p, x=xy[0], y=xy[1]) for p, xy in spots.items()]
        )
    ]
    models = models_from_anchors(tracklets, anchors)
    assert models is not None
    for pid, n in colours.items():
        assert distance(models[pid], colour(n)) < 0.01
    assert models_from_anchors(tracklets, []) is None


def test_models_roundtrip(tmp_path: Path) -> None:
    from padel.players.anchors import load_models, save_models

    models = {"J1": (0.5, 0.5), "J2": (1.0, 0.0), "J3": (0.0, 1.0), "J4": (0.2, 0.8)}
    save_models(tmp_path, models)
    assert load_models(tmp_path) == models
    assert load_models(tmp_path / "nada") is None
