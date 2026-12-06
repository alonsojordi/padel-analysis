"""Synthetic camera models shared by court tests (no real video)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import numpy.typing as npt

from padel.court.homography import FloatArray

if TYPE_CHECKING:
    from padel.court.camera import Camera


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


def render_court(
    camera: Camera,
    *,
    seed: int = 0,
    occluders: bool = True,
) -> npt.NDArray[np.uint8]:
    """Synthetic BGR frame of a padel court as seen by ``camera`` (no real footage)."""
    import cv2

    from padel.court.geometry import LINES

    w, h = camera.image_size
    rng = np.random.default_rng(seed)
    img = np.full((h, w, 3), (120, 120, 125), np.uint8)  # surroundings: grey
    hom = camera.homography().matrix()

    def to_px(pts: np.ndarray) -> np.ndarray:
        return project(hom, pts)

    # Grass (court + 1 m around), drawn as a filled polygon of the visible part.
    from padel.court.homography import Homography, court_mask

    mask = court_mask(Homography(court_to_image=hom.tolist()), (w, h), margin_m=0.3)
    grass = np.zeros_like(img)
    grass[:] = (70, 175, 120)  # BGR green
    noise = rng.normal(0, 8, img.shape).astype(np.int16)
    grass = np.clip(grass.astype(np.int16) + noise, 0, 255).astype(np.uint8)
    img[mask > 0] = grass[mask > 0]
    # Sand patches.
    for _ in range(25):
        cx, cy = rng.integers(0, w), rng.integers(h // 2, h)
        cv2.circle(img, (int(cx), int(cy)), int(rng.integers(5, 25)), (150, 190, 185), -1)

    # Painted lines (5 cm wide): sample densely, draw with depth-dependent thickness.
    for name in ("near_service", "far_service", "center"):
        (x0, y0), (x1, y1) = LINES[name]
        ts = np.linspace(0, 1, 400)
        pts3 = np.stack([x0 + ts * (x1 - x0), y0 + ts * (y1 - y0), np.zeros_like(ts)], axis=1)
        pix, depth = camera.project(pts3)
        for (u0, v0), (u1, v1), d in zip(pix[:-1], pix[1:], depth[:-1], strict=True):
            if d <= 0.2:
                continue
            thick = max(1, round(float(camera.params.focal_px * 0.05 / d)))
            cv2.line(img, (int(u0), int(v0)), (int(u1), int(v1)), (235, 238, 240), thick)

    # Net: dark mesh band from floor to 0.88 m with a white tape on top.
    corners = np.array([[0, 10, 0], [10, 10, 0], [10, 10, 0.86], [0, 10, 0.86]], float)
    pix, _ = camera.project(corners)
    overlay = img.copy()
    cv2.fillPoly(overlay, [np.round(pix).astype(np.int32)], (40, 45, 40))
    img = cv2.addWeighted(overlay, 0.45, img, 0.55, 0)
    tape = np.array([[0, 10, 0.86], [10, 10, 0.86], [10, 10, 0.92], [0, 10, 0.92]], float)
    pix, _ = camera.project(tape)
    cv2.fillPoly(img, [np.round(pix).astype(np.int32)], (235, 235, 235))

    # Distractors: a white banner high up, dark glass posts, player-like blobs.
    cv2.rectangle(img, (int(w * 0.3), int(h * 0.30)), (int(w * 0.7), int(h * 0.32)), (230,) * 3, -1)
    if occluders:
        cv2.rectangle(img, (int(w * 0.15), 0), (int(w * 0.20), h), (20, 20, 20), -1)
        cv2.rectangle(img, (int(w * 0.87), 0), (int(w * 0.95), h), (20, 20, 20), -1)
        for _ in range(2):
            cx, cy = int(rng.integers(w // 4, 3 * w // 4)), int(rng.integers(h // 2, h))
            cv2.ellipse(img, (cx, cy), (40, 120), 0, 0, 360, (60, 60, 160), -1)
    return img
