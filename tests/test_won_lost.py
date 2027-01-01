"""Where points are won and lost (C1): synthetic positions and reviewed points only."""

from pathlib import Path

import numpy as np

from padel.metrics.positions import Positions, save_positions
from padel.points import review as rv
from padel.points.segment import Point, save_points
from padel.report import won_lost as wl


def _positions() -> Positions:
    t = np.arange(0.0, 100.0, 0.1)
    x = np.full((4, len(t)), np.nan)
    y = np.full((4, len(t)), np.nan)
    x[0], y[0] = 2.0, 4.0  # J1 near the back
    x[1], y[1] = 8.0, 7.0
    x[3, t > 50], y[3, t > 50] = 3.0, 15.0  # J4 only seen after 50 s
    return Positions(t=t, x=x, y=y, play=np.ones(len(t), dtype=bool))


def _point(pid: int, end: float, **kw: object) -> rv.RPoint:
    return rv.RPoint(id=pid, start=end - 10, end=end, status="reviewed", **kw)  # type: ignore[arg-type]


def test_position_is_taken_shortly_before_the_end() -> None:
    at = wl.position_at_last_hit(_positions(), "J1", 20.0)
    assert at == (2.0, 4.0)
    assert wl.position_at_last_hit(_positions(), "J4", 20.0) is None  # not seen yet


def test_only_reviewed_points_with_known_hitter_and_result_count() -> None:
    pts = [
        _point(1, 20.0, last_hitter="J1", result="winner"),
        _point(2, 30.0, last_hitter="J2", result="unforced"),
        _point(3, 40.0, last_hitter="unknown", result="winner"),  # hitter unknown
        _point(4, 45.0, last_hitter="J1", result="unknown"),  # outcome unknown
        _point(5, 30.0, last_hitter="J1", result="forced").model_copy(update={"status": "pending"}),
        _point(6, 30.0, last_hitter="J4", result="forced"),  # J4 not seen: no position
    ]
    out = wl.collect(pts, _positions())
    assert [(d.player, d.won) for d in out.dots] == [("J1", True), ("J2", False)]
    assert out.reviewed == 5 and out.total == 6 and out.without_position == 1


def test_page_is_empty_without_review_and_explains_with_it(tmp_path: Path) -> None:
    save_positions(tmp_path, _positions())
    assert wl.page_html("m", tmp_path, "") is None
    save_points(tmp_path, [Point(10, 30, 0.9, 1.0), Point(40, 60, 0.9, 1.0)])
    review = rv.load_review(tmp_path)
    assert review is not None
    rv.update_point(
        review, 1, {"last_hitter": "J1", "result": "winner", "status": "reviewed"}, 100.0
    )
    rv.save_review(tmp_path, review)
    html = wl.page_html("m", tmp_path, "", {"J1": "Ana"})
    assert html is not None
    assert "Dónde se ganan" in html and "Ana" in html
    assert "Faltan 1 por revisar" in html and "Pocos datos" in html and "aproximado" in html
    assert html.count("<img") == 2  # J1 winners, plus the pair A winners; no errors
    assert "Sin datos" in html
    assert wl.write_page(tmp_path, "m", "", {}) == tmp_path / wl.PAGE_FILE
    assert (tmp_path / wl.PAGE_FILE).is_file()
