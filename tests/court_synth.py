"""Synthetic camera models shared by court tests (no real video)."""

from __future__ import annotations

import numpy as np

from padel.court.homography import FloatArray


def camera_homography(
    *,
    height_m: float = 1.2,
    behind_m: float = 1.0,
    focal_px: float = 1100.0,
    image_size: tuple[int, int] = (1920, 1080),
    pitch_deg: float = 6.0,
    roll_deg: float = 0.0,
) -> FloatArray:
    """Court(x, y, 0) -> image homography of a pinhole camera behind the near wall.

    The camera sits at (5, -behind_m, height_m) looking along +y, tilted down by pitch.
    """
    w, h = image_size
    k = np.array([[focal_px, 0, w / 2], [0, focal_px, h / 2], [0, 0, 1]], dtype=np.float64)
    # World axes: x right, y forward (along court), z up. Camera axes: x right, y down, z fwd.
    base = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], dtype=np.float64)
    p = np.deg2rad(pitch_deg)
    pitch = np.array([[1, 0, 0], [0, np.cos(p), -np.sin(p)], [0, np.sin(p), np.cos(p)]])
    r_ = np.deg2rad(roll_deg)
    roll = np.array([[np.cos(r_), -np.sin(r_), 0], [np.sin(r_), np.cos(r_), 0], [0, 0, 1]])
    rot = roll @ pitch @ base
    centre = np.array([5.0, -behind_m, height_m])
    t = -rot @ centre
    # Ground plane z = 0: columns r1, r2, t.
    hmat = k @ np.column_stack([rot[:, 0], rot[:, 1], t])
    return hmat / hmat[2, 2]


def project(hmat: FloatArray, pts: FloatArray) -> FloatArray:
    homog = np.hstack([pts, np.ones((len(pts), 1))]) @ hmat.T
    return homog[:, :2] / homog[:, 2:3]
