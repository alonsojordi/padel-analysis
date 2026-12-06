import numpy as np
import pytest

from padel.court.geometry import KEYPOINTS, LINES, NEAR_SERVICE_Y, court_outline
from padel.court.homography import (
    CalibrationError,
    Homography,
    court_mask,
    fit_homography,
    reprojection_errors,
)
from tests.court_synth import camera_homography, project

VISIBLE = ["FL", "FR", "FSL", "FST", "FSR", "NSL", "NST", "NSR"]


def _marked(hmat: np.ndarray, names: list[str], noise_px: float = 0.0, seed: int = 0):
    rng = np.random.default_rng(seed)
    court = np.array([KEYPOINTS[n] for n in names])  # type: ignore[index]
    img = project(hmat, court) + rng.normal(0, noise_px, (len(names), 2))
    return {n: (float(x), float(y)) for n, (x, y) in zip(names, img, strict=True)}


def test_geometry_is_regulation() -> None:
    assert KEYPOINTS["NST"] == (5.0, NEAR_SERVICE_Y)
    assert pytest.approx(3.05) == NEAR_SERVICE_Y
    assert KEYPOINTS["FSR"] == (10.0, 16.95)
    assert LINES["net"] == ((0.0, 10.0), (10.0, 10.0))
    assert court_outline(1.5)[0] == (-1.5, -1.5)


@pytest.mark.parametrize("roll", [0.0, 2.5])
def test_fit_recovers_synthetic_camera(roll: float) -> None:
    true_h = camera_homography(roll_deg=roll)
    marked = _marked(true_h, VISIBLE)

    fitted = fit_homography(marked)  # type: ignore[arg-type]

    errors = reprojection_errors(fitted, marked)  # type: ignore[arg-type]
    assert max(errors.values()) < 1e-3
    # Round trip: image -> court lands on the right metre coordinates.
    pts = np.array([[2.0, 5.0], [7.5, 15.0], [5.0, 10.0]])
    back = fitted.to_court(fitted.to_image(pts))
    np.testing.assert_allclose(back, pts, atol=1e-6)
    np.testing.assert_allclose(fitted.matrix(), true_h / true_h[2, 2], rtol=1e-5, atol=1e-4)


def test_noisy_points_give_small_position_error() -> None:
    true_h = camera_homography()
    fitted = fit_homography(_marked(true_h, VISIBLE, noise_px=1.0))  # type: ignore[arg-type]
    probe = np.array([[5.0, 2.0], [2.0, 8.0]])  # near half of the court
    pixels = project(true_h, probe)
    error_m = np.linalg.norm(fitted.to_court(pixels) - probe, axis=1)
    assert error_m.max() < 0.10


def test_needs_four_points() -> None:
    with pytest.raises(CalibrationError, match="al menos 4"):
        fit_homography({"FL": (0, 0), "FR": (1, 0), "NSL": (0, 1)})


def test_collinear_court_points_detected() -> None:
    true_h = camera_homography()
    names = ["FSL", "FST", "FSR", "NST"]
    marked = _marked(true_h, names)
    # FSL/FST/FSR + NST are not collinear: works.
    fit_homography(marked)  # type: ignore[arg-type]
    names_line = ["NL", "NR", "FSL"]
    with pytest.raises(CalibrationError):
        fit_homography(_marked(true_h, names_line))  # type: ignore[arg-type]


def test_reprojection_error_flags_wrong_click() -> None:
    true_h = camera_homography()
    marked = _marked(true_h, VISIBLE)
    marked["FST"] = (marked["FST"][0] + 40, marked["FST"][1])
    errors = reprojection_errors(fit_homography(marked), marked)  # type: ignore[arg-type]
    assert max(errors, key=lambda k: errors[k]) == "FST"


def test_court_mask_covers_court_and_margin() -> None:
    true_h = camera_homography()
    h = Homography(court_to_image=true_h.tolist())
    mask = court_mask(h, (1920, 1080))
    inside = project(true_h, np.array([[5.0, 5.0], [0.5, 18.0]]))
    outside = project(true_h, np.array([[-3.0, 6.0], [13.0, 6.0]]))
    for x, y in inside:
        assert mask[int(y), int(x)] == 255
    for x, y in outside:
        if 0 <= x < 1920 and 0 <= y < 1080:
            assert mask[int(y), int(x)] == 0


def test_mixed_points_and_lines_recover_camera() -> None:
    from padel.court.geometry import LINES
    from padel.court.homography import fit_homography_mixed, line_through

    true_h = camera_homography(roll_deg=1.5)
    # The far service line (3 points) + near T: the near service line adds nothing new
    # (it must pass through the x vanishing point), but a side wall line does.
    names = ["FSL", "FST", "FSR", "NST"]
    pts = [(KEYPOINTS[n], tuple(project(true_h, np.array([KEYPOINTS[n]]))[0])) for n in names]

    def image_line(name: str):  # type: ignore[no-untyped-def]
        img = project(true_h, np.array(LINES[name]))
        return (LINES[name], line_through(tuple(img[0]), tuple(img[1])))

    with pytest.raises(CalibrationError):
        fit_homography_mixed(pts, [image_line("near_service")])  # type: ignore[arg-type]

    fitted = fit_homography_mixed(pts, [image_line("left")])  # type: ignore[arg-type]

    np.testing.assert_allclose(fitted.matrix(), true_h / true_h[2, 2], rtol=1e-6, atol=1e-6)


def test_mixed_rejects_insufficient() -> None:
    from padel.court.homography import fit_homography_mixed

    with pytest.raises(CalibrationError):
        fit_homography_mixed([((0.0, 0.0), (1.0, 1.0))])
