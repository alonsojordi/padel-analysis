from __future__ import annotations

import numpy as np

from padel.metrics.physical import (
    compute_metrics,
    find_pairs,
    flipped_points,
    summary_text,
)
from padel.metrics.positions import (
    Positions,
    clean_series,
    load_positions,
    own_half_far,
    save_positions,
    savgol_weights,
    smooth_run,
)
from padel.report.heatmap import density, render


def _positions(n: int = 300, step: float = 0.2) -> Positions:
    t = np.arange(n) * step
    x = np.full((4, n), np.nan)
    y = np.full((4, n), np.nan)
    # J1, J2 near half; J3, J4 far half. J1 runs at 5 m/s along y for 1 s every 10 s.
    x[0], y[0] = 3.0, 5.0
    x[1], y[1] = 7.0, 5.0
    x[2], y[2] = 3.0, 15.0
    x[3], y[3] = 7.0, 15.0
    y[0, 10:15] = 5.0 + 5.0 * (t[10:15] - t[10])
    y[0, 15:] = y[0, 14]
    return Positions(t=t, x=x, y=y, play=np.ones(n, dtype=bool))


def test_savgol_preserves_lines() -> None:
    w = savgol_weights(5)
    assert np.isclose(w.sum(), 1.0)
    line = np.arange(20, dtype=float) * 0.5
    assert np.allclose(smooth_run(line, 5)[2:-2], line[2:-2])


def test_clean_series_removes_jump_and_fills_gap() -> None:
    t = np.arange(30) * 0.2
    x = np.full(30, 5.0)
    y = np.full(30, 4.0)
    x[10] = 9.0  # 4 m in 0.2 s: impossible
    x[15:17] = np.nan
    y[15:17] = np.nan
    sx, sy = clean_series(t, x, y)
    assert np.allclose(sx, 5.0, atol=1e-6)
    assert not np.isnan(sy).any()


def test_clean_series_keeps_long_gap() -> None:
    t = np.arange(30) * 0.2
    x = np.full(30, 5.0)
    y = np.full(30, 4.0)
    x[10:20] = np.nan
    y[10:20] = np.nan
    sx, _ = clean_series(t, x, y)
    assert np.isnan(sx[12])


def test_pairs_follow_the_sides() -> None:
    assert find_pairs(_positions()) == [("J1", "J2"), ("J3", "J4")]


def test_metrics_distance_and_sprint() -> None:
    m = compute_metrics(_positions())
    j1 = m.players[0]
    assert abs(j1.distance_m - 4.0) < 0.1
    assert j1.sprints == 1
    assert m.players[1].distance_m == 0.0
    assert m.players[2].far_half and not m.players[0].far_half
    assert m.pairs[0].mean_distance_m > 3.9
    assert "J1" in summary_text(m)


def test_flip_after_change_of_ends() -> None:
    pos = _positions(n=400)
    # J1 goes to the far half for the second half of the match
    pos.y[0, 200:] = 15.0
    far = own_half_far(pos)
    assert not far[0, 10] and far[0, 399]
    x, y = flipped_points(pos, 0)
    assert np.all(y < 10.5)
    assert np.isclose(x[-1], 7.0)


def test_positions_roundtrip(tmp_path) -> None:  # type: ignore[no-untyped-def]
    pos = _positions()
    save_positions(tmp_path, pos)
    back = load_positions(tmp_path)
    assert back is not None and np.allclose(back.x, pos.x, equal_nan=True)


def test_heatmap_peak_and_render() -> None:
    x = np.full(50, 2.0)
    y = np.full(50, 4.0)
    d = density(x, y)
    assert np.isclose(d.max(), 1.0)
    row, col = np.unravel_index(d.argmax(), d.shape)
    assert abs(row * 0.5 - 4.0) < 1.0 and abs(col * 0.5 - 2.0) < 1.0
    img = render(x, y, "J1")
    assert img.ndim == 3 and img.shape[2] == 3
