from pathlib import Path

import cv2
import numpy as np

from padel.metrics.physical import MatchMetrics, PairMetrics, PlayerMetrics
from padel.points.segment import Point
from padel.report.html import WARNING, render_report


def _player(pid: str) -> PlayerMetrics:
    return PlayerMetrics(pid, 600.0, 1200.0, 1.5, 5.0, 3, 20.0, 30.0, 50.0, False)


def test_report_has_warning_players_points_and_embedded_map(tmp_path: Path) -> None:
    maps = tmp_path / "heatmaps"
    maps.mkdir()
    ok, buf = cv2.imencode(".jpg", np.zeros((8, 8, 3), np.uint8))
    assert ok
    (maps / "J1_giro.jpg").write_bytes(buf.tobytes())
    metrics = MatchMetrics(
        players=[_player("J1"), _player("J2")],
        pairs=[PairMetrics(("J1", "J2"), 3.2, 60.0, True)],
    )
    points = [Point(10.0, 25.0, 0.9, 1.0), Point(70.0, 75.0, 0.2, 0.5)]
    html = render_report("2026-12-06_1140", metrics, points, tmp_path)
    assert WARNING[:30] in html
    assert "data:image/jpeg;base64," in html
    assert "J1" in html and "J2" in html
    assert "0:10 - 0:25" in html and "(revisar)" in html
    assert "http://" not in html and "https://" not in html


def test_report_without_points(tmp_path: Path) -> None:
    html = render_report("x", MatchMetrics(players=[], pairs=[]), None, tmp_path)
    assert "—" in html


def test_report_links_only_existing_clips(tmp_path: Path) -> None:
    (tmp_path / "clips").mkdir()
    (tmp_path / "clips" / "punto-01.mp4").write_bytes(b"x")
    points = [Point(10.0, 25.0, 0.9, 1.0), Point(70.0, 75.0, 0.9, 0.5)]
    html = render_report("x", MatchMetrics(players=[], pairs=[]), points, tmp_path)
    assert 'href="clips/punto-01.mp4"' in html
    assert "punto-02.mp4" not in html


def test_report_uses_names_only_when_file_exists(tmp_path: Path) -> None:
    metrics = MatchMetrics(players=[_player("J1")], pairs=[])
    assert "Ana" not in render_report("x", metrics, None, tmp_path)
    (tmp_path / "player_names.json").write_text('{"J1": "Ana"}', encoding="utf-8")
    assert "<h3>Ana</h3>" in render_report("x", metrics, None, tmp_path)
    (tmp_path / "player_names.json").write_text("no es json", encoding="utf-8")
    assert "<h3>J1</h3>" in render_report("x", metrics, None, tmp_path)
