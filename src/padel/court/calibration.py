"""Court calibration of a match: automatic first, manual as a fallback.

Writes ``calibration.json`` and ``calibration.jpg`` (court drawn over a frame) into the
match folder. Both stay in ``work_dir``, never in the repository.
"""

from __future__ import annotations

import itertools
import json
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import cv2
import numpy as np
import numpy.typing as npt
from pydantic import BaseModel, ConfigDict

from padel.court.autocal import (
    NET_TAPE_Z,
    AutoCalibrationError,
    DetectedLine,
    auto_calibrate,
    draw_detections,
    semi_calibrate,
)
from padel.court.camera import Camera, CameraParams
from padel.court.geometry import KEYPOINTS, LINES, NET_Y, WIDTH, KeypointName, Point
from padel.court.homography import (
    CalibrationError,
    Homography,
    fit_homography,
    reprojection_errors,
)
from padel.video.frames import VideoSource

CALIBRATION_FILE = "calibration.json"
OVERLAY_FILE = "calibration.jpg"
DEBUG_FILE = "calibration_debug.jpg"
CALIBRATION_VERSION = 1
SEMI_ORDER: tuple[KeypointName, ...] = ("NL", "NR", "FL", "FR")
MIN_AUTO_CONFIDENCE = 0.6
WARN_REPROJECTION_FRACTION = 0.01  # of image width, see docs/04 §3

Image = npt.NDArray[Any]


class Calibration(BaseModel):
    model_config = ConfigDict(frozen=True)

    version: int = CALIBRATION_VERSION
    method: Literal["auto", "semi", "manual"]
    image_size: tuple[int, int]
    homography: Homography
    camera: CameraParams | None = None
    confidence: float | None = None
    points: dict[KeypointName, Point] | None = None
    side_points: dict[str, Point] | None = None  # clicks on the side wall bases (LA, LB, RA, RB)
    reprojection_px: dict[KeypointName, float] | None = None
    source_digest: str
    created_at: datetime

    @property
    def max_reprojection_fraction(self) -> float:
        if not self.reprojection_px:
            return 0.0
        return max(self.reprojection_px.values()) / self.image_size[0]


def read_frames(video: Path | VideoSource, count: int = 15) -> list[Image]:
    """``count`` frames spread over the video (skipping the first and last 5 %)."""
    if not isinstance(video, Path):
        times = np.linspace(video.duration * 0.05, video.duration * 0.95, count)
        found = [video.frame_at(float(t)) for t in times]
        frames_read = [f.copy() for f in found if f is not None]
        if not frames_read:
            raise CalibrationError("No se han podido leer fotogramas del vídeo.")
        return frames_read
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise CalibrationError("No se puede abrir la copia ligera del vídeo.")
    try:
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if total <= 0:
            raise CalibrationError("La copia ligera del vídeo está vacía.")
        indices = np.linspace(total * 0.05, total * 0.95, count).astype(int)
        frames: list[Image] = []
        for idx in indices:
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(idx))
            ok, frame = cap.read()
            if ok:
                frames.append(frame)
        if not frames:
            raise CalibrationError("No se han podido leer fotogramas del vídeo.")
        return frames
    finally:
        cap.release()


def median_frame(frames: list[Image]) -> Image:
    result: Image = np.median(np.stack(frames), axis=0).astype(np.uint8)
    return result


def _draw_segment(img: Image, pts: npt.NDArray[np.float64], color: tuple[int, int, int]) -> None:
    for (u0, v0), (u1, v1) in itertools.pairwise(pts):
        if max(abs(u0), abs(v0), abs(u1), abs(v1)) < 1e5:
            cv2.line(img, (int(u0), int(v0)), (int(u1), int(v1)), color, 2, cv2.LINE_AA)


def draw_overlay(frame: Image, calibration: Calibration) -> Image:
    """Court lines projected over the frame, for a visual check."""
    out: Image = frame.copy()
    ts = np.linspace(0.0, 1.0, 60)
    camera = Camera(calibration.camera, calibration.image_size) if calibration.camera else None
    hom = calibration.homography
    for name, ((x0, y0), (x1, y1)) in LINES.items():
        pts2 = np.stack([x0 + ts * (x1 - x0), y0 + ts * (y1 - y0)], axis=1)
        if camera is not None:
            pix, depth = camera.project(np.column_stack([pts2, np.zeros(len(ts))]))
            pix = pix[depth > 0.1]
        else:
            pix = hom.to_image(pts2)
        color = (0, 220, 255) if name in ("left", "right", "near_end", "far_end") else (255, 0, 255)
        _draw_segment(out, pix, color)
    if camera is not None:
        tape = np.column_stack([ts * WIDTH, np.full(len(ts), NET_Y), np.full(len(ts), NET_TAPE_Z)])
        pix, depth = camera.project(tape)
        _draw_segment(out, pix[depth > 0.1], (255, 255, 0))
    if calibration.points:
        for name, (u, v) in calibration.points.items():
            cv2.circle(out, (int(u), int(v)), 5, (0, 0, 255), 2)
            cv2.putText(out, name, (int(u) + 6, int(v) - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.5,
                        (0, 0, 255), 1, cv2.LINE_AA)  # fmt: skip
    for name, (u, v) in (calibration.side_points or {}).items():
        cv2.circle(out, (int(u), int(v)), 5, (0, 255, 0), 2)
        cv2.putText(out, name, (int(u) + 6, int(v) - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.5,
                    (0, 255, 0), 1, cv2.LINE_AA)  # fmt: skip
    labels = {
        "auto": f"automatica, confianza {(calibration.confidence or 0):.2f}",
        "semi": "automatica + red y fondo",
        "manual": "manual",
    }
    label = labels[calibration.method]
    cv2.putText(out, f"Calibracion {label}", (12, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.8,
                (0, 0, 0), 4, cv2.LINE_AA)  # fmt: skip
    cv2.putText(out, f"Calibracion {label}", (12, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.8,
                (255, 255, 255), 2, cv2.LINE_AA)  # fmt: skip
    return out


def calibrate_auto(
    frames: list[Image], source_digest: str, found: dict[str, DetectedLine] | None = None
) -> Calibration:
    result = auto_calibrate(frames, found)
    h, w = frames[0].shape[:2]
    return Calibration(
        method="auto",
        image_size=(w, h),
        homography=result.camera.homography(),
        camera=result.camera.params,
        confidence=result.confidence,
        source_digest=source_digest,
        created_at=datetime.now(tz=UTC),
    )


def calibrate_semi(
    frames: list[Image],
    clicks: Mapping[KeypointName, Point],
    source_digest: str,
    found: dict[str, DetectedLine] | None = None,
    side_clicks: Mapping[str, Point] | None = None,
) -> Calibration:
    result = semi_calibrate(frames, dict(clicks), found, dict(side_clicks or {}) or None)
    h, w = frames[0].shape[:2]
    hom = result.camera.homography()
    return Calibration(
        method="semi",
        image_size=(w, h),
        homography=hom,
        camera=result.camera.params,
        confidence=round(result.plausibility, 3),
        points=dict(clicks),
        side_points=dict(side_clicks) if side_clicks else None,
        reprojection_px=reprojection_errors(hom, clicks),
        source_digest=source_digest,
        created_at=datetime.now(tz=UTC),
    )


def calibrate_manual(
    points: Mapping[KeypointName, Point], image_size: tuple[int, int], source_digest: str
) -> Calibration:
    hom = fit_homography(points)
    return Calibration(
        method="manual",
        image_size=image_size,
        homography=hom,
        points=dict(points),
        reprojection_px=reprojection_errors(hom, points),
        source_digest=source_digest,
        created_at=datetime.now(tz=UTC),
    )


def recalibrate_from_clicks(
    match_dir: Path, proxy: Path | VideoSource, source_digest: str
) -> CalibrationOutcome:
    """Redo a semi-automatic calibration with the clicks already stored (no new clicks).

    The previous result is kept as ``calibration_anterior.json`` for comparison.
    """
    existing = load_calibration(match_dir)
    if existing is None or not existing.points:
        return CalibrationOutcome(
            calibration=None,
            created=False,
            overlay=None,
            message="no hay puntos guardados; calibra con padel calibrate",
        )
    frames = read_frames(proxy)
    background = median_frame(frames)
    found: dict[str, DetectedLine] = {}
    new = calibrate_semi(frames, existing.points, source_digest, found, existing.side_points)
    cv2.imwrite(str(match_dir / DEBUG_FILE), draw_detections(background, found))
    backup = match_dir / "calibration_anterior.json"
    if not backup.exists():
        backup.write_text(existing.model_dump_json(indent=2), encoding="utf-8")
    overlay = save_calibration(match_dir, new, background)
    return CalibrationOutcome(
        calibration=new,
        created=True,
        overlay=overlay,
        message=f"recalculado con los puntos guardados ({len(found)} líneas detectadas)",
    )


def load_calibration(match_dir: Path) -> Calibration | None:
    path = match_dir / CALIBRATION_FILE
    if not path.is_file():
        return None
    return Calibration.model_validate(json.loads(path.read_text(encoding="utf-8")))


def save_calibration(match_dir: Path, calibration: Calibration, frame: Image) -> Path:
    tmp = match_dir / f"{CALIBRATION_FILE}.tmp"
    tmp.write_text(calibration.model_dump_json(indent=2), encoding="utf-8")
    tmp.replace(match_dir / CALIBRATION_FILE)
    overlay = match_dir / OVERLAY_FILE
    cv2.imwrite(str(overlay), draw_overlay(frame, calibration))
    return overlay


def proposed_points(calibration: Calibration) -> dict[KeypointName, Point]:
    """Keypoints projected with an existing calibration (start point for manual mode)."""
    pts = calibration.homography.to_image(list(KEYPOINTS.values()))
    w, h = calibration.image_size
    out: dict[KeypointName, Point] = {}
    for name, (u, v) in zip(KEYPOINTS, pts, strict=True):
        if -0.02 * w <= u <= 1.02 * w and -0.02 * h <= v <= 1.02 * h:
            out[name] = (float(u), float(v))
    return out


MarkPoints = Callable[
    [Image, dict[KeypointName, Point] | None, tuple[KeypointName, ...] | None],
    dict[KeypointName, Point] | None,
]


class CalibrationOutcome(BaseModel):
    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    calibration: Calibration | None
    created: bool
    overlay: Path | None
    message: str


def run_calibration(
    match_dir: Path,
    proxy: Path | VideoSource,
    source_digest: str,
    *,
    manual: bool = False,
    force: bool = False,
    mark_points: MarkPoints | None = None,
    mark_sides: Callable[[Image], dict[str, Point] | None] | None = None,
    auto_threshold: float = MIN_AUTO_CONFIDENCE,
    progress: Callable[[int, int], None] | None = None,
) -> CalibrationOutcome:
    """Calibrate a match. Automatic first; manual if asked or if automatic is not reliable.

    Resumable: an existing calibration for the same proxy is kept unless ``force``.
    """
    existing = load_calibration(match_dir)
    if (
        existing is not None
        and existing.source_digest == source_digest
        and existing.version == CALIBRATION_VERSION
        and not force
        and not manual
    ):
        return CalibrationOutcome(
            calibration=existing,
            created=False,
            overlay=match_dir / OVERLAY_FILE,
            message="ya estaba calibrado",
        )

    frames = read_frames(proxy)
    if progress:
        progress(1, 3)
    background = median_frame(frames)
    auto: Calibration | None = None
    reason = ""
    found: dict[str, DetectedLine] = {}
    try:
        auto = calibrate_auto(frames, source_digest, found)
    except (AutoCalibrationError, CalibrationError, ValueError) as exc:
        reason = str(exc).rstrip(".")
    # What the detector saw, to diagnose problems (stays in the match folder).
    cv2.imwrite(str(match_dir / DEBUG_FILE), draw_detections(background, found))
    if progress:
        progress(2, 3)

    if auto is not None and not manual and (auto.confidence or 0) >= auto_threshold:
        overlay = save_calibration(match_dir, auto, background)
        if progress:
            progress(3, 3)
        return CalibrationOutcome(
            calibration=auto,
            created=True,
            overlay=overlay,
            message=f"calibrado automáticamente (confianza {auto.confidence:.2f})",
        )

    if auto is not None and not manual:
        reason = f"la calibración automática no es fiable (confianza {auto.confidence:.2f})"
    if mark_points is None:
        if auto is not None:
            # Keep the low-confidence result for review, flagged in its overlay.
            overlay = save_calibration(match_dir, auto, background)
            return CalibrationOutcome(
                calibration=auto,
                created=True,
                overlay=overlay,
                message=f"{reason}; revisa la imagen o calibra a mano con --manual",
            )
        if force:
            # The user asked to redo it: do not leave an old result that looks current.
            for stale in (CALIBRATION_FILE, OVERLAY_FILE):
                (match_dir / stale).unlink(missing_ok=True)
        return CalibrationOutcome(
            calibration=None, created=False, overlay=None, message=f"{reason}; usa --manual"
        )

    proposal = proposed_points(auto) if auto is not None else None
    if not manual and "near_service" in found and "centre" in found:
        # The painted lines were found: only ask for the net posts and far corners (4 clicks).
        posts = mark_points(background, proposal, SEMI_ORDER)
        if posts is None:
            return CalibrationOutcome(
                calibration=existing, created=False, overlay=None, message="cancelado"
            )
        sides = mark_sides(background) if mark_sides is not None else None
        try:
            semi = calibrate_semi(frames, posts, source_digest, found, sides)
        except (AutoCalibrationError, CalibrationError, ValueError) as exc:
            semi, reason = None, str(exc).rstrip(".")
        if semi is not None and (semi.confidence or 0) > 0:
            overlay = save_calibration(match_dir, semi, background)
            if progress:
                progress(3, 3)
            return CalibrationOutcome(
                calibration=semi,
                created=True,
                overlay=overlay,
                message="calibrado con las líneas automáticas y puntos tuyos",
            )
    points = mark_points(background, proposal, None)
    if points is None:
        return CalibrationOutcome(
            calibration=existing, created=False, overlay=None, message="cancelado"
        )
    h, w = background.shape[:2]
    calibration = calibrate_manual(points, (w, h), source_digest)
    overlay = save_calibration(match_dir, calibration, background)
    message = "calibrado a mano"
    if calibration.max_reprojection_fraction > WARN_REPROJECTION_FRACTION:
        worst = max(
            calibration.reprojection_px or {}, key=lambda k: (calibration.reprojection_px or {})[k]
        )
        message += f"; aviso: el punto {worst} no encaja bien, revisa la imagen"
    if progress:
        progress(3, 3)
    return CalibrationOutcome(
        calibration=calibration, created=True, overlay=overlay, message=message
    )
