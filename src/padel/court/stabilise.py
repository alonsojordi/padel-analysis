"""Camera drift: some recordings settle slowly (the phone sags or the zoom creeps) for minutes.

The calibration is made for one position of the camera. This stage measures, every few seconds, how
the picture has moved with respect to a reference moment (a similarity transform from the static
upper part of the picture: stands, glass, advertising) and the tracking maps the players' feet back
to the reference picture before using the calibration. Result in ``camera_motion.json`` (match
folder, never in the repository).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import cv2
import numpy as np
import numpy.typing as npt
from pydantic import BaseModel, ConfigDict

from padel.video.frames import VideoSource

MOTION_FILE = "camera_motion.json"
STATIC_FRACTION = 0.58  # only the top of the picture is used (players walk below)
MIN_INLIERS = 40
STEP_S = 10.0
FEATURES = 2000

Image = npt.NDArray[np.uint8]
FloatArray = npt.NDArray[np.float64]


class MotionKey(BaseModel):
    model_config = ConfigDict(frozen=True)

    t: float
    matrix: list[list[float]]  # 2x3: current picture -> reference picture
    inliers: int


class CameraMotion(BaseModel):
    model_config = ConfigDict(frozen=True)

    reference_t: float
    keys: list[MotionKey]

    def matrix_at(self, t: float) -> FloatArray:
        """Transform at time ``t``: linear between the two nearest keys, identity if none."""
        if not self.keys:
            return np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])
        times = [k.t for k in self.keys]
        if t <= times[0]:
            return np.asarray(self.keys[0].matrix, dtype=np.float64)
        if t >= times[-1]:
            return np.asarray(self.keys[-1].matrix, dtype=np.float64)
        hi = int(np.searchsorted(times, t))
        a, b = self.keys[hi - 1], self.keys[hi]
        f = (t - a.t) / (b.t - a.t)
        m = (1 - f) * np.asarray(a.matrix) + f * np.asarray(b.matrix)
        result: FloatArray = m
        return result

    def correct(self, t: float, points: FloatArray) -> FloatArray:
        """Map image points (N x 2) seen at time ``t`` to the reference picture."""
        m = self.matrix_at(t)
        pts = np.asarray(points, dtype=np.float64).reshape(-1, 2)
        out: FloatArray = pts @ m[:, :2].T + m[:, 2]
        return out


def load_motion(match_dir: Path) -> CameraMotion | None:
    path = match_dir / MOTION_FILE
    if not path.is_file():
        return None
    return CameraMotion.model_validate_json(path.read_text(encoding="utf-8"))


def _features(image: Image) -> tuple[list[cv2.KeyPoint], npt.NDArray[np.uint8]]:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    mask = np.zeros_like(gray)
    mask[: int(gray.shape[0] * STATIC_FRACTION)] = 255
    orb = cv2.ORB_create(nfeatures=FEATURES)  # type: ignore[attr-defined]
    keypoints, descriptors = orb.detectAndCompute(gray, mask)
    return list(keypoints), descriptors


def estimate_between(image: Image, reference: Image) -> tuple[npt.NDArray[np.float64], int] | None:
    """Similarity transform taking ``image`` onto ``reference`` and how many matches support it."""
    kp_a, des_a = _features(image)
    kp_b, des_b = _features(reference)
    if des_a is None or des_b is None or len(kp_a) < MIN_INLIERS or len(kp_b) < MIN_INLIERS:
        return None
    matcher = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
    matches = matcher.match(des_a, des_b)
    if len(matches) < MIN_INLIERS:
        return None
    src = np.array([kp_a[m.queryIdx].pt for m in matches], dtype=np.float32)
    dst = np.array([kp_b[m.trainIdx].pt for m in matches], dtype=np.float32)
    matrix, inliers = cv2.estimateAffinePartial2D(
        src, dst, method=cv2.RANSAC, ransacReprojThreshold=2.0
    )
    if matrix is None or inliers is None or int(inliers.sum()) < MIN_INLIERS:
        return None
    return np.asarray(matrix, dtype=np.float64), int(inliers.sum())


def estimate_motion(
    video: VideoSource,
    reference_t: float,
    step_s: float = STEP_S,
    progress: Callable[[int, int], None] | None = None,
) -> CameraMotion:
    """Measure the drift of the whole video with respect to the picture at ``reference_t``."""
    reference = video.frame_at(reference_t)
    if reference is None:
        raise ValueError("no se pudo leer el fotograma de referencia")
    reference = np.asarray(reference, dtype=np.uint8)
    times = [float(t) for t in np.arange(0.0, video.duration, step_s)]
    keys: list[MotionKey] = []
    for n, t in enumerate(times, start=1):
        frame = video.frame_at(t)
        if frame is not None:
            found = estimate_between(np.asarray(frame, dtype=np.uint8), reference)
            if found is not None:
                matrix, inliers = found
                keys.append(MotionKey(t=t, matrix=matrix.tolist(), inliers=inliers))
        if progress:
            progress(n, len(times))
    return CameraMotion(reference_t=reference_t, keys=keys)


def save_motion(match_dir: Path, motion: CameraMotion) -> Path:
    path = match_dir / MOTION_FILE
    tmp = path.with_suffix(".part")
    tmp.write_text(json.dumps(motion.model_dump(), indent=1), encoding="utf-8")
    tmp.replace(path)
    return path


def drift_summary(motion: CameraMotion) -> tuple[float, float]:
    """(largest shift in pixels of the picture centre, largest scale change) over the video."""
    shifts, scales = [], []
    for k in motion.keys:
        m = np.asarray(k.matrix)
        scale = float(np.hypot(m[0, 0], m[1, 0]))
        scales.append(abs(scale - 1.0))
        shifts.append(float(np.hypot(m[0, 2], m[1, 2])))
    return (max(shifts, default=0.0), max(scales, default=0.0))
