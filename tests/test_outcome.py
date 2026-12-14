import numpy as np

from padel.points.outcome import decide, find_bounces, find_kinks, hitter_side, team_on_side

NOHIT = np.array([])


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
    hits = np.array([4.0])
    assert decide([(5.0, 5.0, 3.0)], hits, 7.0, 50).loser == "near"
    assert decide([(5.0, 5.0, 15.0)], hits, 7.0, 50).loser == "far"


def test_bounce_then_wall_is_still_a_good_return() -> None:  # R. 14(c)
    hits = np.array([4.0])
    out = decide([(5.0, 5.0, 15.0), (5.5, 5.0, 25.0)], hits, 7.0, 50)
    assert out.loser == "far"  # the later bounce is outside: ignored, an inside one exists


def test_ball_out_makes_the_hitter_lose() -> None:  # R. 13(g)
    hits = np.array([4.0])
    out = decide([(5.0, 10.8, 21.0)], hits, 7.0, 50, hitter="near")
    assert out.loser == "near"
    assert decide([(5.0, 10.8, 21.0)], hits, 7.0, 50).loser is None


def test_wall_before_bounce_is_left_undetermined() -> None:  # R. 13(g)
    out = decide([(5.0, 5.0, 15.0)], np.array([4.0]), 7.0, 50, kinks=[4.5])
    assert out.loser is None


def test_doubtful_cases_are_left_undetermined() -> None:
    assert decide([(3.0, 5.0, 3.0)], np.array([4.0]), 7.0, 50).loser is None  # no bounce after hit
    assert decide([(5.0, 5.0, 10.3)], np.array([4.0]), 7.0, 50).loser is None  # by the net
    assert decide([], NOHIT, 7.0, 50).loser is None
    assert decide([(5.0, 5.0, 3.0)], np.array([4.0]), 7.0, 3).loser is None  # ball barely seen
    short = decide([(1.5, 5.0, 15.0)], np.array([1.0, 2.0]), 4.0, 50, point_start=0.5)
    assert short.loser is None  # serve fault or let: R. 7, 9, 13(q)


def test_kinks_find_wall_contact_not_bounce() -> None:
    t = np.arange(0, 2, 1 / 60)
    x = np.where(t < 1.0, 100 + 600 * t, 700 - 600 * (t - 1.0))  # reverses at 1 s
    y = np.full_like(t, 300.0)
    assert len(find_kinks(t, x, y, [])) == 1
    assert find_kinks(t, x, y, [1.0]) == []


def test_team_on_side_and_hitter() -> None:
    ids = ("J1", "J2", "J3", "J4")
    t = np.arange(0, 10.0, 1.0)
    y = np.vstack([np.full(10, 3.0), np.full(10, 4.0), np.full(10, 16.0), np.full(10, 15.0)])
    pairs = [("J1", "J2"), ("J3", "J4")]
    assert team_on_side(t, y, pairs, ids, 0, 9, near=True) == ("J1", "J2")
    assert team_on_side(t, y, pairs, ids, 0, 9, near=False) == ("J3", "J4")
    assert hitter_side(t, y, 3.0, 14.0) == "far"
    assert hitter_side(t, y, 3.0, 5.0) == "near"


def test_bounce_long_after_the_last_hit_is_not_play() -> None:
    out = decide([(9.0, 5.0, 15.0)], np.array([4.0]), 12.0, 50)
    assert out.loser is None


def test_ball_in_the_air_far_outside_is_not_trusted() -> None:
    out = decide([(5.0, 25.7, 12.0)], np.array([4.5]), 7.0, 50, hitter="near")
    assert out.loser is None
