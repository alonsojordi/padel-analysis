from pathlib import Path

import cv2
import numpy as np
import pytest

from padel.court.calibration import (
    CALIBRATION_FILE,
    OVERLAY_FILE,
    load_calibration,
    run_calibration,
)
from padel.court.camera import Camera
from padel.court.geometry import KEYPOINTS
from tests.court_synth import render_court
from tests.test_autocal import REALISTIC


def _synthetic_proxy(path: Path, cam: Camera, frames: int = 20) -> None:
    w, h = cam.image_size
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter.fourcc(*"MJPG"), 10, (w, h))
    for i in range(frames):
        writer.write(render_court(cam, seed=i))
    writer.release()


@pytest.fixture
def match(tmp_path: Path) -> tuple[Path, Path, Camera]:
    cam = Camera(REALISTIC, (1280, 720))
    proxy = tmp_path / "proxy.avi"
    _synthetic_proxy(proxy, cam)
    return tmp_path, proxy, cam


def test_auto_calibration_writes_outputs_and_resumes(match: tuple[Path, Path, Camera]) -> None:
    match_dir, proxy, _ = match
    steps: list[int] = []

    outcome = run_calibration(match_dir, proxy, "abc", progress=lambda d, t: steps.append(d))

    assert outcome.created
    assert outcome.calibration is not None
    assert outcome.calibration.method == "auto"
    assert (match_dir / CALIBRATION_FILE).is_file()
    assert (match_dir / OVERLAY_FILE).is_file()
    assert steps[-1] == 3
    assert load_calibration(match_dir) == outcome.calibration

    again = run_calibration(match_dir, proxy, "abc")
    assert not again.created
    changed = run_calibration(match_dir, proxy, "other-proxy")
    assert changed.created


def test_manual_calibration_uses_marked_points(match: tuple[Path, Path, Camera]) -> None:
    match_dir, proxy, cam = match
    names = ["NST", "NL", "NR", "FL", "FR"]
    exact = {n: tuple(cam.project([(*KEYPOINTS[n], 0.0)])[0][0]) for n in names}
    seen_proposals: list[object] = []

    def fake_marker(frame: np.ndarray, proposal: object, order: object) -> dict:  # type: ignore[type-arg]
        seen_proposals.append(proposal)
        return exact

    outcome = run_calibration(match_dir, proxy, "abc", manual=True, mark_points=fake_marker)

    assert outcome.calibration is not None
    assert outcome.calibration.method == "manual"
    assert outcome.calibration.max_reprojection_fraction < 0.001
    assert seen_proposals and seen_proposals[0]  # auto result offered as a starting point


def test_cancelled_manual_keeps_previous(match: tuple[Path, Path, Camera]) -> None:
    match_dir, proxy, _ = match
    run_calibration(match_dir, proxy, "abc")
    outcome = run_calibration(
        match_dir, proxy, "abc", manual=True, mark_points=lambda f, p, o: None
    )
    assert not outcome.created
    assert outcome.message == "cancelado"
    assert load_calibration(match_dir) is not None


def test_no_court_without_manual_reports_message(tmp_path: Path) -> None:
    proxy = tmp_path / "blank.avi"
    writer = cv2.VideoWriter(str(proxy), cv2.VideoWriter.fourcc(*"MJPG"), 10, (320, 180))
    for _ in range(10):
        writer.write(np.full((180, 320, 3), 120, np.uint8))
    writer.release()
    outcome = run_calibration(tmp_path, proxy, "abc")
    assert outcome.calibration is None
    assert "--manual" in outcome.message


def test_semi_calibration_asks_for_four_points(match: tuple[Path, Path, Camera]) -> None:
    match_dir, proxy, cam = match
    exact = {
        n: tuple(cam.project([(*KEYPOINTS[n], 0.0)])[0][0] + 1.5) for n in ("NL", "NR", "FL", "FR")
    }
    asked: list[object] = []

    def marker(frame: np.ndarray, proposal: object, order: object) -> dict:  # type: ignore[type-arg]
        asked.append(order)
        return exact

    # Force the automatic result to be rejected so the semi-automatic path runs.
    outcome = run_calibration(match_dir, proxy, "abc", mark_points=marker, auto_threshold=1.1)

    assert asked == [("NL", "NR", "FL", "FR")]
    assert outcome.calibration is not None
    assert outcome.calibration.method == "semi"
    near_half = np.array([[1.0, 1.0], [5.0, 3.0], [9.0, 6.0], [2.0, 9.0], [8.0, 9.5]])
    pix, _ = cam.project(np.column_stack([near_half, np.zeros(len(near_half))]))
    back = outcome.calibration.homography.to_court(pix)
    assert np.linalg.norm(back - near_half, axis=1).max() < 0.4
