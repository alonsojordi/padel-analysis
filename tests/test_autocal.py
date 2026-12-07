import numpy as np
import pytest

from padel.court.autocal import AutoCalibrationError, auto_calibrate
from padel.court.camera import Camera, CameraParams
from tests.court_synth import render_court

# Close to the real mount: low phone well behind the near wall (see docs).
REALISTIC = CameraParams(
    focal_px=877, yaw_deg=-1.3, pitch_deg=4.3, roll_deg=1.7, x=4.97, y=-2.6, z=1.24
)


def _frames(params: CameraParams, n: int = 5) -> tuple[Camera, list[np.ndarray]]:
    cam = Camera(params, (1280, 720))
    return cam, [render_court(cam, seed=i) for i in range(n)]


def _position_error_m(true: Camera, est: Camera, pts: np.ndarray) -> float:
    pix, _ = true.project(np.column_stack([pts, np.zeros(len(pts))]))
    back = est.homography().to_court(pix)
    return float(np.linalg.norm(back - pts, axis=1).max())


@pytest.mark.parametrize(
    "params",
    [
        REALISTIC,
        REALISTIC.model_copy(update={"yaw_deg": 2.0, "z": 1.6, "y": -1.5, "focal_px": 800}),
    ],
)
def test_auto_calibration_on_synthetic_frames(params: CameraParams) -> None:
    true_cam, frames = _frames(params)

    result = auto_calibrate(frames)

    near_half = np.array([[1.0, 1.0], [5.0, 3.0], [9.0, 6.0], [2.0, 9.0], [8.0, 9.5]])
    # A camera ~1.2 m high sees the net area at a grazing angle: 0.3 m is the realistic
    # limit there (a manual 5-point calibration with 2 px clicks gives 0.1-0.5 m).
    assert _position_error_m(true_cam, result.camera, near_half) < 0.3
    assert len(result.sidelines) >= 1  # a glass post may hide one side
    assert result.confidence > 0.55


def test_fails_cleanly_without_court() -> None:
    blank = [np.full((720, 1280, 3), 120, np.uint8) for _ in range(3)]
    with pytest.raises(AutoCalibrationError):
        auto_calibrate(blank)


def test_side_clicks_pull_the_camera_towards_the_wall_base() -> None:
    from padel.court.camera import LineObservation, PointObservation, SideObservation, fit_camera

    truth = Camera(
        CameraParams(focal_px=820, yaw_deg=-1.5, pitch_deg=3.5, roll_deg=2.0, x=4.9, y=-1.5, z=1.0),
        (1280, 720),
    )
    near = LineObservation(((0.0, 3.05, 0.0), (10.0, 3.05, 0.0)), _image_line(truth, 3.05))
    posts = [
        PointObservation((0.0, 10.0, 0.0), tuple(truth.project([(0.0, 10.0, 0.0)])[0][0])),
        PointObservation((10.0, 10.0, 0.0), tuple(truth.project([(10.0, 10.0, 0.0)])[0][0])),
    ]
    sides = [
        SideObservation(0.0, tuple(truth.project([(0.0, 4.0, 0.0)])[0][0])),
        SideObservation(0.0, tuple(truth.project([(0.0, 7.0, 0.0)])[0][0])),
        SideObservation(10.0, tuple(truth.project([(10.0, 4.0, 0.0)])[0][0])),
        SideObservation(10.0, tuple(truth.project([(10.0, 7.0, 0.0)])[0][0])),
    ]
    fit = fit_camera((1280, 720), [near], posts, sides=sides)
    got = fit.camera.project([(0.0, 6.0, 0.0), (10.0, 2.0, 0.0)])[0]
    want = truth.project([(0.0, 6.0, 0.0), (10.0, 2.0, 0.0)])[0]
    assert np.max(np.abs(got - want)) < 3.0


def _image_line(camera: Camera, y: float) -> tuple[float, float, float]:
    from padel.court.homography import line_through

    p = camera.project([(0.0, y, 0.0), (10.0, y, 0.0)])[0]
    return line_through((float(p[0][0]), float(p[0][1])), (float(p[1][0]), float(p[1][1])))
