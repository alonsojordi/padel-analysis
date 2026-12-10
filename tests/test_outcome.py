import numpy as np

from padel.points.outcome import decide, find_bounces, team_on_side


def _track(bounce_t: float, fps: int = 60) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    t = np.arange(0, 2, 1 / fps)
    y = 400 - 120 * np.abs(t - bounce_t) * 4  # falls, hits the floor at bounce_t, rises
    return t, np.full_like(t, 500.0), y


def test_finds_the_floor_contact() -> None:
    t, x, y = _track(1.0)
    found = find_bounces(t, x, y)
    assert len(found) == 1 and abs(found[0].t - 1.0) < 0.05


def test_ignores_direction_change_at_a_hit() -> None:
    t, x, y = _track(1.0)
    assert find_bounces(t, x, y, hits=np.array([1.0])) == []


def test_last_bounce_side_loses() -> None:
    out = decide([(5.0, 5.0, 3.0)], np.array([4.0]), 7.0, 50)
    assert out.loser == "near" and out.confidence > 0.7
    assert decide([(5.0, 5.0, 15.0)], np.array([4.0]), 7.0, 50).loser == "far"


def test_doubtful_cases_are_left_undetermined() -> None:
    assert decide([(5.0, 5.0, 3.0)], np.array([6.0]), 7.0, 50).loser is None  # hit after bounce
    assert decide([(5.0, 12.0, 3.0)], np.array([]), 7.0, 50).loser is None  # outside
    assert decide([(5.0, 5.0, 10.3)], np.array([]), 7.0, 50).loser is None  # by the net
    assert decide([], np.array([]), 7.0, 50).loser is None
    assert decide([(5.0, 5.0, 3.0)], np.array([]), 7.0, 3).loser is None  # ball barely seen


def test_team_on_side() -> None:
    ids = ("J1", "J2", "J3", "J4")
    t = np.arange(0, 10.0, 1.0)
    y = np.vstack([np.full(10, 3.0), np.full(10, 4.0), np.full(10, 16.0), np.full(10, 15.0)])
    pairs = [("J1", "J2"), ("J3", "J4")]
    assert team_on_side(t, y, pairs, ids, 0, 9, near=True) == ("J1", "J2")
    assert team_on_side(t, y, pairs, ids, 0, 9, near=False) == ("J3", "J4")
