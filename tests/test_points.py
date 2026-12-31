from __future__ import annotations

import numpy as np
import pytest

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


def test_points_from_hits_use_silences() -> None:
    from padel.points.audio import hit_times

    pos = _match([(10.0, 22.0), (40.0, 48.0)])
    hits = np.concatenate([np.arange(10.0, 22.0, 1.2), np.arange(40.0, 48.0, 1.0)])
    found = find_points(pos, hits)
    assert len(found) == 2
    assert abs(found[0].start - 10.0) < 0.5 and abs(found[1].end - 48.0) < 0.5
    assert hit_times(np.zeros(16000), 16000).size == 0


def test_hit_times_finds_clicks() -> None:
    from padel.points.audio import hit_times

    rate = 16000
    x = np.random.default_rng(1).normal(0, 0.001, rate * 10)
    for t in (2.0, 4.5, 7.0):
        x[int(t * rate) : int(t * rate) + 40] += 0.5
    found = hit_times(x, rate)
    assert len(found) == 3
    assert np.allclose(found, [2.0, 4.5, 7.0], atol=0.1)


def test_score_points() -> None:
    from padel.eval.points_eval import score_points
    from padel.points.segment import Point

    found = [Point(10.0, 20.0, 0.8, 1.0), Point(30.0, 31.0, 0.3, 1.0)]
    score = score_points(found, [(11.0, 21.5), (50.0, 60.0)])
    assert (score.reference, score.detected, score.matched) == (2, 2, 1)
    assert score.recall == 0.5 and score.precision == 0.5


def test_hit_events_drop_long_loud_sounds(monkeypatch: pytest.MonkeyPatch) -> None:
    from padel.points import audio

    rate = 16000
    rng = np.random.default_rng(0)
    x = rng.normal(0, 0.001, rate * 6)
    x[rate : rate + 40] += rng.normal(0, 0.5, 40)  # click: a few ms
    x[3 * rate : 3 * rate + 4000] += rng.normal(0, 0.5, 4000)  # long noise burst: 0.25 s
    assert audio.hit_times(x, rate).size == 2
    monkeypatch.setattr(audio, "MAX_HIT_WIDTH_S", 0.1)
    times = audio.hit_times(x, rate)
    assert times.size == 1 and abs(times[0] - 1.0) < 0.1


def test_clock_never_shows_sixty_seconds() -> None:
    from padel.points.segment import clock

    assert clock(599.97) == "10:00.0"
    assert clock(65.04) == "1:05.0"
    assert clock(0.0) == "0:00.0"
