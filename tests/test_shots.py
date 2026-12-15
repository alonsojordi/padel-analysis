import json
from pathlib import Path

import numpy as np

from padel.shots.detect import Turn, direction_changes, find_shots, hitter
from padel.shots.stage import SHOTS_FILE, summary

PLAYERS_X = np.array([[2.0], [8.0], [2.0], [8.0]])
PLAYERS_Y = np.array([[3.0], [3.0], [17.0], [17.0]])
POS_T = np.array([0.0])


def _to_court(x: float, y: float) -> tuple[float, float]:
    return x / 100.0, y / 100.0  # 1 m = 100 px, invented


def _path(points: list[tuple[float, float, float]]) -> list[tuple[float, float, float]]:
    return points


def test_straight_ball_has_no_turn_and_a_bounce_back_has_one() -> None:
    straight = [(i * 0.05, 100 + 10 * i, 100.0) for i in range(30)]
    assert direction_changes(straight) == []
    bounce = [(i * 0.05, 100 + 10 * i, 100.0) for i in range(15)]
    bounce += [(0.75 + i * 0.05, 240 - 10 * i, 100.0) for i in range(1, 15)]
    turns = direction_changes(bounce)
    assert len(turns) == 1 and abs(turns[0].t - 0.7) < 0.1 and turns[0].angle_deg > 150


def test_hitter_is_the_closest_and_doubtful_when_two_are_alike() -> None:
    who, dist, doubt = hitter(0.0, (2.5, 3.0), POS_T, PLAYERS_X, PLAYERS_Y)
    assert who == "J1" and abs(dist - 0.5) < 1e-9 and not doubt
    who, _, doubt = hitter(0.0, (5.0, 3.0), POS_T, PLAYERS_X, PLAYERS_Y)
    assert doubt  # J1 and J2 are both 3 m away
    assert hitter(0.0, (5.0, 5.0), np.zeros(0), PLAYERS_X, PLAYERS_Y)[0] == ""


def test_sound_near_a_player_is_a_shot_and_far_from_everyone_is_a_bounce() -> None:
    ball = [(t, 230.0, 300.0) for t in (4.9, 5.0, 5.1)] + [(t, 500.0, 1000.0) for t in (7.9, 8.0)]
    shots = find_shots(
        np.array([5.0, 8.0]), [Turn(5.0, 90.0)], ball, _to_court, POS_T, PLAYERS_X, PLAYERS_Y,
        0.0, 10.0,
    )  # fmt: skip
    assert [(s.t, s.player, s.source) for s in shots] == [(5.0, "J1", "audio+bola")]


def test_strong_turn_without_sound_counts_only_if_very_close() -> None:
    ball = [(t, 210.0, 300.0) for t in (4.9, 5.0, 5.1)]
    shots = find_shots(
        np.zeros(0), [Turn(5.0, 80.0), Turn(6.0, 40.0)], ball, _to_court, POS_T, PLAYERS_X,
        PLAYERS_Y, 0.0, 10.0,
    )  # fmt: skip
    assert [(s.source, s.player) for s in shots] == [("bola", "J1")]


def test_without_ball_sound_gives_the_moment_but_no_player() -> None:
    shots = find_shots(np.array([2.0]), [], [], None, POS_T, PLAYERS_X, PLAYERS_Y, 0.0, 10.0)
    assert len(shots) == 1 and shots[0].player == "" and shots[0].doubtful


def test_summary_counts(tmp_path: Path) -> None:
    result = {
        "points": [
            {
                "shots": [
                    {"t": 1.0, "player": "J1", "source": "audio+bola", "distance_m": 0.5,
                     "doubtful": False},
                    {"t": 2.0, "player": "", "source": "audio", "distance_m": -1.0,
                     "doubtful": True},
                ]
            }
        ]
    }  # fmt: skip
    s = summary(result)
    assert s["shots"] == 2 and s["doubtful"] == 0.5 and s["with_ball"] == 0.5
    (tmp_path / SHOTS_FILE).write_text(json.dumps(result), encoding="utf-8")
