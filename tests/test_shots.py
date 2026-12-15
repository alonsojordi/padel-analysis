import json
from pathlib import Path

import numpy as np

from padel.players.identity import Frame, PlayerState, TrackResult
from padel.players.track_stage import Tracks
from padel.shots.detect import Turn, direction_changes, find_shots, hitter
from padel.shots.stage import SHOTS_FILE, player_boxes, summary

# four players, one sample at t=0: boxes x1, y1, x2, y2 in pixels (each 100 px tall)
BOX_T = np.array([0.0])
BOXES = np.array(
    [
        [[100.0, 200.0, 150.0, 300.0]],
        [[500.0, 200.0, 550.0, 300.0]],
        [[100.0, 600.0, 150.0, 700.0]],
        [[500.0, 600.0, 550.0, 700.0]],
    ]
)


def test_straight_ball_has_no_turn_and_a_bounce_back_has_one() -> None:
    straight = [(i * 0.05, 100 + 10 * i, 100.0) for i in range(30)]
    assert direction_changes(straight) == []
    bounce = [(i * 0.05, 100 + 10 * i, 100.0) for i in range(15)]
    bounce += [(0.75 + i * 0.05, 240 - 10 * i, 100.0) for i in range(1, 15)]
    turns = direction_changes(bounce)
    assert len(turns) == 1 and abs(turns[0].t - 0.7) < 0.1 and turns[0].angle_deg > 150


def test_hitter_is_the_closest_box_and_doubtful_when_two_are_alike() -> None:
    who, dist, doubt = hitter(0.0, (125.0, 250.0), BOX_T, BOXES)  # inside J1's box
    assert who == "J1" and dist == 0.0 and not doubt
    who, dist, _ = hitter(0.0, (190.0, 250.0), BOX_T, BOXES)  # 40 px right of J1: 0.4 heights
    assert who == "J1" and abs(dist - 0.4) < 1e-9
    assert hitter(0.0, (325.0, 250.0), BOX_T, BOXES)[2]  # halfway between J1 and J2
    assert hitter(0.0, (1.0, 1.0), np.zeros(0), BOXES)[0] == ""
    assert hitter(9.0, (125.0, 250.0), BOX_T, BOXES)[0] == ""  # no sample near that time


def test_sound_near_a_player_is_a_shot_and_far_from_everyone_is_a_bounce() -> None:
    ball = [(t, 125.0, 250.0) for t in (4.9, 5.0, 5.1)] + [(t, 330.0, 450.0) for t in (7.9, 8.0)]
    two = np.repeat(BOXES, 2, axis=1)  # the same boxes at t=5 and t=8
    shots = find_shots(
        np.array([5.0, 8.0]), [Turn(5.0, 90.0)], ball, np.array([5.0, 8.0]), two, 0.0, 10.0
    )
    assert [(s.t, s.player, s.source) for s in shots] == [(5.0, "J1", "audio+bola")]


def test_strong_turn_without_sound_counts_only_if_very_close() -> None:
    ball = [(t, 125.0, 250.0) for t in (4.9, 5.0, 5.1)]
    shots = find_shots(
        np.zeros(0), [Turn(5.0, 80.0), Turn(6.0, 40.0)], ball, np.array([5.0]), BOXES, 0.0, 10.0
    )
    assert [(s.source, s.player) for s in shots] == [("bola", "J1")]


def test_without_ball_sound_gives_the_moment_but_no_player() -> None:
    shots = find_shots(np.array([2.0]), [], [], BOX_T, BOXES, 0.0, 10.0)
    assert len(shots) == 1 and shots[0].player == "" and shots[0].doubtful


def test_player_boxes_from_tracks() -> None:
    frames = [
        Frame(
            t=1.0,
            players=[
                PlayerState(player_id="J2", state="seen", box=(1.0, 2.0, 3.0, 4.0)),
                PlayerState(player_id="J1", state="unset"),
            ],
        )
    ]
    tracks = Tracks(result=TrackResult(frames=frames, identity_breaks=[]), segments=[])
    t, boxes = player_boxes(tracks)
    assert list(t) == [1.0] and list(boxes[1, 0]) == [1.0, 2.0, 3.0, 4.0]
    assert np.isnan(boxes[0, 0]).all()


def test_summary_counts(tmp_path: Path) -> None:
    result = {
        "points": [
            {
                "shots": [
                    {"t": 1.0, "player": "J1", "source": "audio+bola", "distance": 0.1,
                     "doubtful": False},
                    {"t": 2.0, "player": "", "source": "audio", "distance": -1.0,
                     "doubtful": True},
                ]
            }
        ]
    }  # fmt: skip
    s = summary(result)
    assert s["shots"] == 2 and s["doubtful"] == 0.5 and s["with_ball"] == 0.5
    (tmp_path / SHOTS_FILE).write_text(json.dumps(result), encoding="utf-8")
