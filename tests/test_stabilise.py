"""Camera drift: a shifted and slightly zoomed copy of a picture is brought back onto it."""

from __future__ import annotations

import cv2
import numpy as np

from padel.court.stabilise import CameraMotion, MotionKey, estimate_between


def textured(seed: int = 4) -> np.ndarray:
    rng = np.random.default_rng(seed)
    image = rng.integers(0, 255, (720, 1280, 3), dtype=np.uint8)
    image = cv2.GaussianBlur(image, (0, 0), 2.0)
    for _ in range(80):
        x, y = int(rng.integers(0, 1200)), int(rng.integers(0, 380))
        cv2.rectangle(
            image, (x, y), (x + 40, y + 25), tuple(int(v) for v in rng.integers(0, 255, 3)), -1
        )
    return image


def test_estimate_recovers_shift_and_zoom() -> None:
    ref = textured()
    # The camera moved: picture shifted 12 px right, 2 px down and zoomed out by 2.5 %.
    matrix = np.array([[0.975, 0.0, 12.0], [0.0, 0.975, 2.0]])
    moved = cv2.warpAffine(ref, matrix, (1280, 720))
    found = estimate_between(moved, ref)
    assert found is not None
    back, inliers = found
    assert inliers >= 40
    point = np.array([[100.0, 100.0]])
    seen = point @ matrix[:, :2].T + matrix[:, 2]  # where that point appears in the moved picture
    motion = CameraMotion(
        reference_t=0.0, keys=[MotionKey(t=0.0, matrix=back.tolist(), inliers=inliers)]
    )
    assert np.allclose(motion.correct(5.0, seen), point, atol=1.0)


def test_motion_interpolates_between_keys_and_is_identity_without_keys() -> None:
    shift = lambda dx: [[1.0, 0.0, dx], [0.0, 1.0, 0.0]]  # noqa: E731
    motion = CameraMotion(
        reference_t=100.0,
        keys=[
            MotionKey(t=0.0, matrix=shift(10.0), inliers=99),
            MotionKey(t=10.0, matrix=shift(0.0), inliers=99),
        ],
    )
    assert np.allclose(motion.correct(5.0, np.array([[50.0, 20.0]])), [[55.0, 20.0]])
    assert np.allclose(motion.correct(99.0, np.array([[50.0, 20.0]])), [[50.0, 20.0]])
    empty = CameraMotion(reference_t=0.0, keys=[])
    assert np.allclose(empty.correct(3.0, np.array([[7.0, 8.0]])), [[7.0, 8.0]])
