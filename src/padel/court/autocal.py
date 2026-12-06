"""Automatic court calibration from video frames (classical computer vision).

Strategy for a low phone behind the near wall (see docs/03-guia-grabacion.md):

1. Median of frames spread over the match: players disappear, the court stays.
2. Masks: grass (green) and thin bright structures (white lines, net tape).
3. Find the near service line (long, almost horizontal, on the grass), the centre line
   (almost vertical, starting at the near service line) and the white net tape (long,
   almost horizontal, just above the top end of the visible centre line).
4. Fit the 7 physical camera parameters to those lines (``camera.fit_camera``).
5. Score: how well the projected model lines land on the detected line pixels.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import cv2
import numpy as np
import numpy.typing as npt

from padel.court.camera import (
    Camera,
    CameraFit,
    LineObservation,
    PointObservation,
    fit_camera,
)
from padel.court.geometry import CENTER_X, LINES, NEAR_SERVICE_Y, NET_Y, WIDTH
from padel.court.homography import ImageLine

Image = npt.NDArray[Any]

NET_TAPE_Z = 0.89  # metres: 0.88 at the centre, 0.92 at the posts


class AutoCalibrationError(Exception):
    """A required court reference was not found. The message is shown to the user."""


@dataclass(frozen=True)
class DetectedLine:
    line: ImageLine
    p0: tuple[float, float]  # visible extent (pixels)
    p1: tuple[float, float]
    support: int  # number of mask pixels on the line


@dataclass
class AutoCalibration:
    fit: CameraFit
    near_service: DetectedLine
    centre: DetectedLine
    net_tape: DetectedLine
    sidelines: list[DetectedLine]
    coverage: float  # 0-1, fraction of projected painted-line samples on line pixels
    notes: list[str] = field(default_factory=list)

    @property
    def camera(self) -> Camera:
        return self.fit.camera

    @property
    def confidence(self) -> float:
        """0-1 heuristic combining line residual and coverage."""
        residual_term = float(np.exp(-self.fit.line_rms_px / 4.0))
        return round(0.5 * residual_term + 0.5 * self.coverage, 3)


def median_background(frames: Sequence[Image]) -> Image:
    if not frames:
        raise AutoCalibrationError("No hay fotogramas para calibrar.")
    stack = np.stack(frames, axis=0)
    background: Image = np.median(stack, axis=0).astype(np.uint8)
    return background


def grass_mask(img: Image) -> Image:
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    raw = ((h >= 25) & (h <= 95) & (s >= 45) & (v >= 40)).astype(np.uint8) * 255
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
    mask: Image = cv2.morphologyEx(raw, cv2.MORPH_CLOSE, kernel)
    return mask


def bright_line_mask(img: Image, kernel_px: int = 17) -> Image:
    """Thin structures brighter than their surroundings and not saturated in colour."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (kernel_px, kernel_px))
    tophat = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, kernel)
    sat = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)[..., 1]
    mask = ((tophat >= 25) & (sat <= 90)).astype(np.uint8) * 255
    return mask


def _segments(mask: Image, min_len: int) -> npt.NDArray[np.float64]:
    lines = cv2.HoughLinesP(
        mask, 1, np.pi / 720, threshold=40, minLineLength=min_len, maxLineGap=25
    )
    if lines is None:
        return np.zeros((0, 4))
    return lines.reshape(-1, 4).astype(np.float64)


def _angle_deg(seg: npt.NDArray[np.float64]) -> float:
    x0, y0, x1, y1 = seg
    return float(np.degrees(np.arctan2(y1 - y0, x1 - x0)) % 180.0)


def _refine(mask: Image, seg: npt.NDArray[np.float64], band_px: float = 4.0) -> DetectedLine:
    """Fit a line to all mask pixels within ``band_px`` of the segment's infinite line."""
    x0, y0, x1, y1 = seg
    d = np.array([x1 - x0, y1 - y0])
    d /= np.linalg.norm(d)
    n = np.array([-d[1], d[0]])
    ys, xs = np.nonzero(mask)
    pts = np.stack([xs, ys], axis=1).astype(np.float64)
    dist = np.abs((pts - [x0, y0]) @ n)
    along = (pts - [x0, y0]) @ d
    length = float(np.hypot(x1 - x0, y1 - y0))
    near = pts[(dist <= band_px) & (along >= -30) & (along <= length + 30)]
    if len(near) < 10:
        near = np.array([[x0, y0], [x1, y1]])
    vx, vy, cx, cy = cv2.fitLine(near.astype(np.float32), cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
    direction = np.array([vx, vy], dtype=np.float64)
    centre = np.array([cx, cy], dtype=np.float64)
    t = (near - centre) @ direction
    p0 = centre + t.min() * direction
    p1 = centre + t.max() * direction
    a, b = -direction[1], direction[0]
    c = -(a * centre[0] + b * centre[1])
    return DetectedLine(
        line=(float(a), float(b), float(c)),
        p0=(float(p0[0]), float(p0[1])),
        p1=(float(p1[0]), float(p1[1])),
        support=len(near),
    )


def painted_score(det: DetectedLine, grass: Image, offset_px: float = 9.0) -> float:
    """Fraction of samples along the line with grass on BOTH sides.

    Painted court lines lie on the grass; post edges, the net base and glass frames do not.
    """
    h, w = grass.shape[:2]
    p0, p1 = np.asarray(det.p0), np.asarray(det.p1)
    d = p1 - p0
    length = float(np.linalg.norm(d))
    if length < 1:
        return 0.0
    n = np.array([-d[1], d[0]]) / length
    ok = total = 0
    for t in np.linspace(0.05, 0.95, 40):
        c = p0 + t * d
        a, b = c + offset_px * n, c - offset_px * n
        if not all(0 <= q[0] < w and 0 <= q[1] < h for q in (c, a, b)):
            continue
        total += 1
        ok += int(grass[int(a[1]), int(a[0])] > 0 and grass[int(b[1]), int(b[0])] > 0)
    return ok / total if total else 0.0


def _merge_best(
    mask: Image,
    segs: npt.NDArray[np.float64],
    score_bonus: npt.NDArray[np.float64] | None = None,
    grass: Image | None = None,
    min_painted: float = 0.5,
) -> DetectedLine | None:
    """Refine each candidate and keep the best one.

    With ``grass``, candidates must look painted on the grass and the score is weighted by it.
    """
    best: tuple[float, DetectedLine] | None = None
    for i, seg in enumerate(segs):
        det = _refine(mask, seg)
        score = det.support * (score_bonus[i] if score_bonus is not None else 1.0)
        if grass is not None:
            painted = painted_score(det, grass)
            if painted < min_painted:
                continue
            score *= painted
        if best is None or score > best[0]:
            best = (score, det)
    return best[1] if best else None


def _y_at(line: ImageLine, x: float) -> float:
    a, b, c = line
    return -(a * x + c) / b


def detect_lines(
    img: Image, found: dict[str, DetectedLine] | None = None
) -> tuple[DetectedLine, DetectedLine, DetectedLine]:
    """Find near service line, centre line and net tape. ``found`` collects partial results."""
    found = found if found is not None else {}
    h, w = img.shape[:2]
    grass = grass_mask(img)
    bright = bright_line_mask(img)
    on_grass = cv2.bitwise_and(
        bright, cv2.dilate(grass, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15)))
    )

    segs = _segments(on_grass, min_len=w // 10)
    if len(segs) == 0:
        raise AutoCalibrationError("No se ven líneas blancas sobre el césped.")
    angles = np.array([_angle_deg(s) for s in segs])
    tilt = np.minimum(angles, 180 - angles)
    mid_y = (segs[:, 1] + segs[:, 3]) / 2
    horizontal = segs[(tilt <= 12) & (mid_y > h * 0.45)]
    if len(horizontal) == 0:
        raise AutoCalibrationError("No se encuentra la línea de saque cercana.")
    near = _merge_best(on_grass, horizontal, grass=grass)
    if near is None:
        raise AutoCalibrationError("No se encuentra la línea de saque cercana.")
    found["near_service"] = near

    vertical = segs[np.abs(angles - 90) <= 25]
    centre: DetectedLine | None = None
    if len(vertical):
        lows = np.maximum(vertical[:, 1], vertical[:, 3])
        xs_low = np.where(vertical[:, 1] > vertical[:, 3], vertical[:, 0], vertical[:, 2])
        gap = np.abs(lows - np.array([_y_at(near.line, x) for x in xs_low]))
        mid_x = (vertical[:, 0] + vertical[:, 2]) / 2
        ok = (gap <= 40) & (mid_x > w * 0.2) & (mid_x < w * 0.8)
        if ok.any():
            centre = _merge_best(on_grass, vertical[ok], grass=grass)
    if centre is None:
        raise AutoCalibrationError("No se encuentra la línea central de saque.")
    found["centre"] = centre

    top_y = min(centre.p0[1], centre.p1[1])
    centre_x = float(np.mean([centre.p0[0], centre.p1[0]]))
    tape_region: Image = np.zeros_like(bright)
    y_lo, y_hi = max(0, int(top_y - 140)), max(0, int(top_y + 5))
    tape_region[y_lo:y_hi] = bright[y_lo:y_hi]
    tape_segs = _segments(tape_region, min_len=w // 8)
    tape: DetectedLine | None = None
    if len(tape_segs):
        t_angles = np.array([_angle_deg(s) for s in tape_segs])
        t_tilt = np.minimum(t_angles, 180 - t_angles)
        cand = tape_segs[t_tilt <= 12]
        spans = [(min(s[0], s[2]) <= centre_x <= max(s[0], s[2])) for s in cand]
        cand = cand[np.array(spans, dtype=bool)] if len(cand) else cand
        if len(cand):
            # Prefer the lowest long bright line just above the centre line top.
            mids = (cand[:, 1] + cand[:, 3]) / 2
            bonus = 1.0 + (mids - y_lo) / max(1.0, y_hi - y_lo)
            tape = _merge_best(tape_region, cand, bonus)
    if tape is None:
        raise AutoCalibrationError("No se encuentra la cinta blanca de la red.")
    found["net_tape"] = tape
    return near, centre, tape


def _robust_line(points: npt.NDArray[np.float64], iterations: int = 3) -> DetectedLine | None:
    """Huber line fit with outlier trimming (posts and players break the boundary)."""
    pts = points
    for _ in range(iterations):
        if len(pts) < 15:
            return None
        vx, vy, cx, cy = cv2.fitLine(pts.astype(np.float32), cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
        n = np.array([-vy, vx], dtype=np.float64)
        dist = np.abs((pts - [cx, cy]) @ n)
        keep = dist <= max(3.0, float(np.percentile(dist, 70)))
        pts = pts[keep]
    if len(pts) < 15:
        return None
    vx, vy, cx, cy = cv2.fitLine(pts.astype(np.float32), cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
    d = np.array([vx, vy], dtype=np.float64)
    c0 = np.array([cx, cy], dtype=np.float64)
    t = (pts - c0) @ d
    p0, p1 = c0 + t.min() * d, c0 + t.max() * d
    a, b = -d[1], d[0]
    return DetectedLine(
        line=(float(a), float(b), float(-(a * c0[0] + b * c0[1]))),
        p0=(float(p0[0]), float(p0[1])),
        p1=(float(p1[0]), float(p1[1])),
        support=len(pts),
    )


def detect_sidelines(
    img: Image, near: DetectedLine, centre: DetectedLine, tape: DetectedLine
) -> tuple[DetectedLine | None, DetectedLine | None]:
    """Side walls have no painted line: use where the grass ends, between net and near line."""
    grass = grass_mask(img)
    h, w = grass.shape
    centre_x = float(np.mean([centre.p0[0], centre.p1[0]]))
    y_top = int(max(tape.p0[1], tape.p1[1])) + 5
    left_pts: list[tuple[float, float]] = []
    right_pts: list[tuple[float, float]] = []
    run = 12
    for y in range(max(0, y_top), h):
        y_near = min(_y_at(near.line, 0.0), _y_at(near.line, float(w - 1)))
        if y > y_near:
            break
        row = grass[y] > 0
        # cumulative run of grass pixels: first index where `run` consecutive grass pixels start
        ok = np.convolve(row.astype(np.int32), np.ones(run, np.int32), "valid") == run
        idx = np.nonzero(ok)[0]
        if len(idx) == 0:
            continue
        first, last = float(idx[0]), float(idx[-1] + run - 1)
        if 0 < first < centre_x - 40:
            left_pts.append((first, float(y)))
        if centre_x + 40 < last < w - 1:
            right_pts.append((last, float(y)))
    left = _robust_line(np.array(left_pts)) if left_pts else None
    right = _robust_line(np.array(right_pts)) if right_pts else None
    return left, right


def _coverage(camera: Camera, line_pixels: Image) -> float:
    """Fraction of visible projected near-service/centre samples that hit line pixels."""
    h, w = line_pixels.shape[:2]
    near_ok = cv2.dilate(line_pixels, np.ones((5, 5), np.uint8))
    hits = total = 0
    for name in ("near_service", "center"):
        (x0, y0), (x1, y1) = LINES[name]
        ts = np.linspace(0, 1, 200)
        pts = np.stack([x0 + ts * (x1 - x0), y0 + ts * (y1 - y0), np.zeros_like(ts)], axis=1)
        pix, depth = camera.project(pts)
        for (u, v), d in zip(pix, depth, strict=True):
            if d > 0.1 and 0 <= u < w and 0 <= v < h:
                total += 1
                hits += int(near_ok[int(v), int(u)] > 0)
    return hits / total if total else 0.0


def draw_detections(img: Image, found: dict[str, DetectedLine]) -> Image:
    """Debug view: what the detector found (to diagnose a failed calibration)."""
    out: Image = img.copy()
    colours = {
        "near_service": (255, 0, 255),
        "centre": (255, 0, 255),
        "net_tape": (255, 255, 0),
        "left": (0, 220, 255),
        "right": (0, 220, 255),
    }
    for name, det in found.items():
        p0 = (int(det.p0[0]), int(det.p0[1]))
        p1 = (int(det.p1[0]), int(det.p1[1]))
        cv2.line(out, p0, p1, colours.get(name, (0, 0, 255)), 3, cv2.LINE_AA)
        cv2.putText(out, name, p1, cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2)
    return out


def auto_calibrate(
    frames: Sequence[Image], found: dict[str, DetectedLine] | None = None
) -> AutoCalibration:
    """Calibrate from a few frames of the same fixed camera."""
    found = found if found is not None else {}
    background = median_background(frames)
    h, w = background.shape[:2]
    near, centre, tape = detect_lines(background, found)
    observations = [
        LineObservation(
            ((0.0, NEAR_SERVICE_Y, 0.0), (WIDTH, NEAR_SERVICE_Y, 0.0)), near.line, samples=7
        ),
        LineObservation(((CENTER_X, NEAR_SERVICE_Y, 0.0), (CENTER_X, NET_Y, 0.0)), centre.line),
        LineObservation(((0.0, NET_Y, NET_TAPE_Z), (WIDTH, NET_Y, NET_TAPE_Z)), tape.line, 0.7),
    ]
    sidelines: list[DetectedLine] = []
    left_side, right_side = detect_sidelines(background, near, centre, tape)
    for x_wall, side, key in ((0.0, left_side, "left"), (WIDTH, right_side, "right")):
        if side is not None:
            found[key] = side
            sidelines.append(side)
            observations.append(
                LineObservation(((x_wall, 0.0, 0.0), (x_wall, NET_Y, 0.0)), side.line, 0.7)
            )
    # The tape ends at the side walls (net posts): a weak hint for the scale.
    tape_left, tape_right = sorted([tape.p0, tape.p1])
    tape_ends = [
        PointObservation((0.0, NET_Y, NET_TAPE_Z), tape_left, weight=0.1),
        PointObservation((WIDTH, NET_Y, NET_TAPE_Z), tape_right, weight=0.1),
    ]
    fit = fit_camera((w, h), observations, tape_ends)
    line_pixels: Image = cv2.bitwise_and(bright_line_mask(background), grass_mask(background))
    coverage = _coverage(fit.camera, cv2.dilate(line_pixels, np.ones((3, 3), np.uint8)))
    return AutoCalibration(fit, near, centre, tape, sidelines, coverage)
