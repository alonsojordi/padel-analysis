"""Clothing colour of a detected person, used only to keep identities apart.

This is NOT face or body recognition (CLAUDE.md): it is a coarse colour histogram of the torso
and of the legs of a box, built and used inside one match folder to tell the four players of
that match apart after they cross or swap sides. It cannot identify anyone outside the match.
See ADR 0006.
"""

from __future__ import annotations

import cv2
import numpy as np
import numpy.typing as npt

Image = npt.NDArray[np.uint8]
Look = tuple[float, ...]

LOOKS_VERSION = "colour-v3"
HUE_BINS = 18  # 10 degrees each (OpenCV hue runs 0-179)
VALUE_EDGES = (0, 50, 90, 130, 170, 210, 256)  # brightness bins for black / grey / white clothes
VALUE_BINS = len(VALUE_EDGES) - 1
PART_SIZE = HUE_BINS + VALUE_BINS
DESCRIPTOR_SIZE = 2 * PART_SIZE  # torso then legs
MIN_SATURATION = 45
MIN_VALUE = 60
TORSO = (0.18, 0.50)  # vertical share of the box
LEGS = (0.55, 0.85)
MARGIN_X = 0.2
MIN_PIXELS = 30


def _part(
    frame: Image, box: tuple[float, float, float, float], band: tuple[float, float]
) -> list[float] | None:
    x1, y1, x2, y2 = box
    h, w = frame.shape[:2]
    bw, bh = x2 - x1, y2 - y1
    left = int(max(x1 + MARGIN_X * bw, 0))
    right = int(min(x2 - MARGIN_X * bw, w))
    top = int(max(y1 + band[0] * bh, 0))
    bottom = int(min(y1 + band[1] * bh, h))
    if right <= left or bottom <= top:
        return None
    crop = frame[top:bottom, left:right]
    if crop.shape[0] * crop.shape[1] < MIN_PIXELS:
        return None
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV).reshape(-1, 3).astype(np.int32)
    hue, sat, val = hsv[:, 0], hsv[:, 1], hsv[:, 2]
    coloured = (val >= MIN_VALUE) & (sat >= MIN_SATURATION)
    hist = np.bincount((hue[coloured] * HUE_BINS) // 180, minlength=HUE_BINS).astype(np.float64)
    hist = 0.25 * np.roll(hist, 1) + 0.5 * hist + 0.25 * np.roll(hist, -1)  # circular blur
    # Everything without a clear hue (black, grey, white) goes by brightness, so a black shirt
    # and a white shirt are told apart even when the exposure shifts them a little.
    bright = np.histogram(val[~coloured], bins=VALUE_EDGES)[0].astype(np.float64)
    padded = np.concatenate(([bright[0]], bright, [bright[-1]]))
    bright = 0.2 * padded[:-2] + 0.6 * padded[1:-1] + 0.2 * padded[2:]
    parts = np.concatenate((hist, bright))
    total = parts.sum()
    if total <= 0:
        return None
    return [float(v) for v in parts / total]


def describe(frame: Image, box: tuple[float, float, float, float]) -> Look | None:
    """Torso and legs colour descriptor (each part sums to 1), or ``None`` if too small."""
    torso = _part(frame, box, TORSO)
    legs = _part(frame, box, LEGS)
    if torso is None or legs is None:
        return None
    return (*torso, *legs)


def distance(a: Look | None, b: Look | None) -> float:
    """0 (same colours) to 1 (nothing in common). Unknown looks count as neutral (0.5)."""
    if a is None or b is None:
        return 0.5
    x, y = np.asarray(a), np.asarray(b)
    total = 0.0
    for lo in (0, PART_SIZE):
        total += 1.0 - float(np.minimum(x[lo : lo + PART_SIZE], y[lo : lo + PART_SIZE]).sum())
    return total / 2


def blend(old: Look, new: Look, alpha: float) -> Look:
    """Slowly move ``old`` towards ``new`` (exponential average, parts stay normalised)."""
    mixed = (1 - alpha) * np.asarray(old) + alpha * np.asarray(new)
    for lo in (0, PART_SIZE):
        mixed[lo : lo + PART_SIZE] /= mixed[lo : lo + PART_SIZE].sum()
    return tuple(float(v) for v in mixed)


def mean_look(looks: list[Look]) -> Look:
    """Average of several looks (parts stay normalised)."""
    mixed = np.mean(np.asarray(looks), axis=0)
    for lo in (0, PART_SIZE):
        mixed[lo : lo + PART_SIZE] /= mixed[lo : lo + PART_SIZE].sum()
    return tuple(float(v) for v in mixed)
