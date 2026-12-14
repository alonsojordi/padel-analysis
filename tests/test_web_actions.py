from pathlib import Path

import numpy as np
import pytest

from padel.court.calibration import CALIBRATION_FILE, OVERLAY_FILE, load_calibration
from padel.court.camera import Camera
from padel.court.geometry import KEYPOINTS
from padel.web import actions
from tests.test_autocal import REALISTIC
from tests.test_calibration import _synthetic_proxy


def test_clean_match_name() -> None:
    assert actions.clean_match_name(" 2026-12-14 ") == "2026-12-14"
    for bad in ("", "a b", "../x", "a/b", ".oculto", "x" * 80, "fin."):
        with pytest.raises(actions.ActionError):
            actions.clean_match_name(bad)


def test_clean_player_names_keeps_only_known_ids() -> None:
    got = actions.clean_player_names({"J1": " Ana ", "J9": "x", "J2": "", "J3": 5})
    assert got == {"J1": "Ana"}
    assert actions.clean_player_names("no") == {}


def test_clean_clicks_validates() -> None:
    ok = actions.clean_clicks({"NL": [10, 20]}, (100, 100))
    assert ok == {"NL": (10.0, 20.0)}
    for bad in (
        {"XX": [1, 1]},
        {"NL": [1]},
        {"NL": ["a", 1]},
        {"NL": [float("nan"), 1]},
        {"NL": [500, 1]},
        [1, 2],
    ):
        with pytest.raises(actions.ActionError):
            actions.clean_clicks(bad, (100, 100))


@pytest.fixture
def synthetic(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Camera]:
    cam = Camera(REALISTIC, (1280, 720))
    proxy = tmp_path / "proxy.avi"
    _synthetic_proxy(proxy, cam)
    match_dir = tmp_path / "work" / "m1"
    match_dir.mkdir(parents=True)
    monkeypatch.setattr(actions, "_load", lambda work, name: (work / name, None))
    monkeypatch.setattr(actions, "open_match_video", lambda *a, **k: proxy)
    monkeypatch.setattr(actions, "calibration_key", lambda *a, **k: "abc")
    return tmp_path / "work", cam


def test_prepare_then_save_clicks(synthetic: tuple[Path, Camera]) -> None:
    work, cam = synthetic
    auto = actions.prepare_calibration(work, work, "m1")
    assert auto["auto_ok"] is True
    assert (work / "m1" / OVERLAY_FILE).is_file()

    manual = actions.prepare_calibration(work, work, "m1", manual=True)
    assert manual["auto_ok"] is False
    assert (work / "m1" / actions.FRAME_FILE).is_file()
    keys = [o["key"] for o in manual["order"]]
    assert set(keys) >= {"NL", "NR", "FL", "FR"}

    exact = {
        n: [float(v + 1.5) for v in cam.project([(*KEYPOINTS[n], 0.0)])[0][0]]
        for n in ("NL", "NR", "FL", "FR")
    }
    (work / "m1" / CALIBRATION_FILE).unlink()
    result = actions.save_clicks(work, work, "m1", exact)
    assert "calibrada" in result["message"]
    calibration = load_calibration(work / "m1")
    assert calibration is not None
    near_half = np.array([[1.0, 1.0], [5.0, 3.0], [9.0, 6.0]])
    pix, _ = cam.project(np.column_stack([near_half, np.zeros(len(near_half))]))
    back = calibration.homography.to_court(pix)
    assert np.linalg.norm(back - near_half, axis=1).max() < 0.5


def test_save_needs_four_points(synthetic: tuple[Path, Camera]) -> None:
    work, _ = synthetic
    with pytest.raises(actions.ActionError):
        actions.save_clicks(work, work, "m1", {"NL": [10, 10], "NR": [200, 10]})
