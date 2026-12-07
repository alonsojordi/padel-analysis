"""Clothing colour of a detected person, used only to keep identities apart.

This is NOT face or body recognition (CLAUDE.md): it is a coarse colour histogram of the torso
box, built and used inside one match folder to tell the four players of that match apart after
they cross or swap sides. It cannot identify anyone outside the match. See ADR 0006.
"""

from __future__ import annotations

import cv2
import numpy as np
import numpy.typing as npt

Image = npt.NDArray[np.uint8]
Look = tuple[float, ...]

HUE_BINS = 18  # 10 degrees each (OpenCV hue runs 0-179)
DESCRIPTOR_SIZE = HUE_BINS + 3  # + dark, white, grey shares
MIN_SATURATION = 45
MIN_VALUE = 60
WHITE_SATURATION = 40
WHITE_VALUE = 170
TORSO_TOP, TORSO_BOTTOM = 0.18, 0.55
TORSO_MARGIN_X = 0.2
MIN_TORSO_PIXELS = 30


def describe(frame: Image, box: tuple[float, float, float, float]) -> Look | None:
    """Colour descriptor (sums to 1) of the torso of ``box``, or ``None`` if it is too small."""
    x1, y1, x2, y2 = box
    h, w = frame.shape[:2]
    bw, bh = x2 - x1, y2 - y1
    left = int(max(x1 + TORSO_MARGIN_X * bw, 0))
    right = int(min(x2 - TORSO_MARGIN_X * bw, w))
    top = int(max(y1 + TORSO_TOP * bh, 0))
    bottom = int(min(y1 + TORSO_BOTTOM * bh, h))
    if right <= left or bottom <= top:
        return None
    crop = frame[top:bottom, left:right]
    if crop.shape[0] * crop.shape[1] < MIN_TORSO_PIXELS:
        return None
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV).reshape(-1, 3).astype(np.int32)
    hue, sat, val = hsv[:, 0], hsv[:, 1], hsv[:, 2]
    dark = val < MIN_VALUE
    white = (~dark) & (sat < WHITE_SATURATION) & (val >= WHITE_VALUE)
    grey = (~dark) & (sat < MIN_SATURATION) & ~white
    coloured = ~(dark | white | grey)
    hist = np.bincount((hue[coloured] * HUE_BINS) // 180, minlength=HUE_BINS).astype(np.float64)
    hist = 0.25 * np.roll(hist, 1) + 0.5 * hist + 0.25 * np.roll(hist, -1)  # circular blur
    parts = np.concatenate((hist, [dark.sum(), white.sum(), grey.sum()]))
    total = parts.sum()
    if total <= 0:
        return None
    return tuple(float(v) for v in parts / total)


def distance(a: Look | None, b: Look | None) -> float:
    """0 (same colours) to 1 (nothing in common). Unknown looks count as neutral (0.5)."""
    if a is None or b is None:
        return 0.5
    return 1.0 - float(np.minimum(np.asarray(a), np.asarray(b)).sum())


def blend(old: Look, new: Look, alpha: float) -> Look:
    """Slowly move ``old`` towards ``new`` (exponential average)."""
    mixed = (1 - alpha) * np.asarray(old) + alpha * np.asarray(new)
    return tuple(float(v) for v in mixed / mixed.sum())
