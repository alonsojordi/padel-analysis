"""Heat maps of player positions drawn on a court diagram (T-32). Uses OpenCV only."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import numpy.typing as npt

from padel.court.geometry import LENGTH, LINES, WIDTH

FloatArray = npt.NDArray[np.float64]

CELL_M = 0.5
PX_PER_M = 40
MARGIN_PX = 30
BLUR_NEAR_M = 0.6
BLUR_FAR_M = 1.0  # the far half is less precise: blur it more
BACKGROUND = (232, 240, 226)  # BGR, soft light green
LINE_COLOUR = (150, 150, 150)
HEAT_COLOUR = (40, 60, 230)  # BGR, soft red-orange


def density(x: FloatArray, y: FloatArray) -> FloatArray:
    """Time spent per cell, blurred, shape (rows along y, cols along x), normalised to max 1."""
    cols, rows = int(WIDTH / CELL_M), int(LENGTH / CELL_M)
    hist, _, _ = np.histogram2d(y, x, bins=[rows, cols], range=[[0.0, LENGTH], [0.0, WIDTH]])
    hist = hist.astype(np.float32)
    near = cv2.GaussianBlur(hist, (0, 0), BLUR_NEAR_M / CELL_M)
    far = cv2.GaussianBlur(hist, (0, 0), BLUR_FAR_M / CELL_M)
    out = near.copy()
    out[rows // 2 :] = far[rows // 2 :]
    peak = float(out.max())
    return (out / peak if peak > 0 else out).astype(np.float64)


def _canvas() -> npt.NDArray[np.uint8]:
    w = int(WIDTH * PX_PER_M) + 2 * MARGIN_PX
    h = int(LENGTH * PX_PER_M) + 2 * MARGIN_PX
    img = np.empty((h, w, 3), dtype=np.uint8)
    img[:] = BACKGROUND
    return img


def _px(px: float, py: float) -> tuple[int, int]:
    """Court metres to pixels: camera end at the bottom, x = 0 on the left."""
    h = int(LENGTH * PX_PER_M) + 2 * MARGIN_PX
    return int(MARGIN_PX + px * PX_PER_M), int(h - MARGIN_PX - py * PX_PER_M)


def render(x: FloatArray, y: FloatArray, title: str) -> npt.NDArray[np.uint8]:
    img = _canvas()
    dens = density(x, y)
    size = (int(WIDTH * PX_PER_M), int(LENGTH * PX_PER_M))
    alpha_court = cv2.resize(dens, size, interpolation=cv2.INTER_CUBIC)[::-1]
    alpha_court = np.clip(alpha_court, 0.0, 1.0) ** 0.8 * 0.85
    top = MARGIN_PX
    left = MARGIN_PX
    region = img[top : top + size[1], left : left + size[0]].astype(np.float64)
    colour = np.array(HEAT_COLOUR, dtype=np.float64)
    region = region * (1 - alpha_court[..., None]) + colour * alpha_court[..., None]
    img[top : top + size[1], left : left + size[0]] = region.astype(np.uint8)
    for a, b in LINES.values():
        thick = 2 if a[1] == b[1] == 10.0 else 1
        cv2.line(img, _px(*a), _px(*b), LINE_COLOUR, thick, cv2.LINE_AA)
    cv2.putText(
        img, title, (MARGIN_PX, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (60, 60, 60), 1, cv2.LINE_AA
    )
    return img


def write_map(path: Path, x: FloatArray, y: FloatArray, title: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    ok, buf = cv2.imencode(".jpg", render(x, y, title), [cv2.IMWRITE_JPEG_QUALITY, 90])
    if not ok:
        raise OSError("No se pudo crear la imagen")
    path.write_bytes(buf.tobytes())


WIN_COLOUR = (70, 160, 60)  # BGR, green: point won with a winning shot
ERROR_COLOUR = (60, 60, 220)  # BGR, red: point lost with an error
DOT_RADIUS_PX = 7


def render_dots(
    dots: list[tuple[float, float, bool]], title: str, subtitle: str = ""
) -> npt.NDArray[np.uint8]:
    """Court diagram with one dot per point: green (``True``) or red (``False``), at (x, y) m."""
    img = _canvas()
    for a, b in LINES.values():
        thick = 2 if a[1] == b[1] == 10.0 else 1
        cv2.line(img, _px(*a), _px(*b), LINE_COLOUR, thick, cv2.LINE_AA)
    for x, y, good in dots:
        centre = _px(min(max(x, 0.0), WIDTH), min(max(y, 0.0), LENGTH))
        cv2.circle(
            img, centre, DOT_RADIUS_PX, WIN_COLOUR if good else ERROR_COLOUR, -1, cv2.LINE_AA
        )
        cv2.circle(img, centre, DOT_RADIUS_PX, (255, 255, 255), 1, cv2.LINE_AA)
    cv2.putText(
        img, title, (MARGIN_PX, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (60, 60, 60), 1, cv2.LINE_AA
    )
    if subtitle:
        h = img.shape[0]
        cv2.putText(
            img,
            subtitle,
            (MARGIN_PX, h - 8),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.45,
            (60, 60, 60),
            1,
            cv2.LINE_AA,
        )
    return img
