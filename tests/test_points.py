from __future__ import annotations

import numpy as np

from padel.metrics.positions import Positions
from padel.points.segment import find_points


def _match(rallies: list[tuple[float, float]], total: float = 120.0) -> Positions:
    """Players jog (2 m/s) during the rallies and stand still otherwise."""
    step = 0.2
    t = np.arange(0, total, step)
    x = np.zeros((4, len(t)))
    y = np.zeros((4, len(t)))
    for k in range(4):
        base_x, base_y = 2.0 + 2 * (k % 2), 4.0 + 10 * (k // 2)
        x[k], y[k] = base_x, base_y
        for a, b in rallies:
            m = (t >= a) & (t < b)
            x[k, m] = base_x + 1.5 * np.sin((t[m] - a) * 2 * np.pi / 1.5)
    return Positions(t=t, x=x, y=y, play=np.ones(len(t), dtype=bool))


def test_finds_each_rally() -> None:
    truth = [(10.0, 22.0), (40.0, 48.0), (70.0, 90.0)]
    found = find_points(_match(truth))
    assert len(found) == 3
    for p, (a, b) in zip(found, truth, strict=True):
        assert abs(p.start - a) <= 2.0 and abs(p.end - b) <= 2.0
        assert p.confidence > 0.5


def test_ignores_standing_still() -> None:
    assert find_points(_match([])) == []
