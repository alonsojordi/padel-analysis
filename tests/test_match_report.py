import numpy as np

from padel.metrics.positions import Positions
from padel.points.segment import Point
from padel.report.match_report import GAP_S, join_points, join_positions


def _pos(n: int) -> Positions:
    t = np.arange(n) * 0.2
    return Positions(t=t, x=np.full((4, n), 5.0), y=np.full((4, n), 3.0), play=np.ones(n, bool))


def test_join_positions_offsets_time() -> None:
    a, b = _pos(10), _pos(5)
    j = join_positions([a, b])
    assert j.x.shape == (4, 15)
    assert j.t[10] == a.t[-1] + GAP_S
    assert np.all(np.diff(j.t) > 0)


def test_join_points_offsets_second_part() -> None:
    a = _pos(10)
    out = join_points([(a, [Point(1, 2, 1, 1)]), (_pos(5), [Point(1, 2, 1, 1)])])
    assert out[1].start == 1 + a.t[-1] + GAP_S
