"""What the web can do besides reading: import a video and calibrate the court (iteration b).

Pure functions on folders and videos (no HTTP), so they are tested with synthetic data. They
reuse the v0 building blocks; nothing here duplicates calibration maths.
"""

from __future__ import annotations

import contextlib
import json
import math
import re
from pathlib import Path
from typing import Any

import cv2

from padel.core.match import MatchInfo, ingest, load_match, source_video
from padel.court.autocal import AutoCalibrationError, DetectedLine, draw_detections
from padel.court.calibration import (
    DEBUG_FILE,
    MIN_AUTO_CONFIDENCE,
    SEMI_ORDER,
    WARN_REPROJECTION_FRACTION,
    calibrate_auto,
    calibrate_manual,
    calibrate_semi,
    load_calibration,
    median_frame,
    proposed_points,
    read_frames,
    save_calibration,
)
from padel.court.geometry import KEYPOINT_LABELS, KEYPOINTS, KeypointName, Point
from padel.court.homography import CalibrationError
from padel.court.manual_ui import ORDER
from padel.players.identity import PLAYER_IDS
from padel.points.audio import AUDIO_FILE, extract_audio
from padel.report.html import NAMES_FILE
from padel.video.frames import OriginalVideo, ProxyVideo, VideoSource
from padel.video.probe import ProbeError, ToolMissingError
from padel.video.proxy import ProxyError, ProxySettings

FRAME_FILE = "calibration_frame.jpg"  # median frame shown to mark the court
MIN_MANUAL_POINTS = 4
NAME_RE = re.compile(r"^\w[\w.-]{0,60}$")
EXPECTED_ERRORS = (
    ToolMissingError,
    ProbeError,
    ProxyError,
    CalibrationError,
    AutoCalibrationError,
    OSError,
    ValueError,
)


class ActionError(Exception):
    """Problem the user can understand. The message is shown as is (no paths)."""


def clean_match_name(name: str) -> str:
    name = name.strip()
    if not NAME_RE.match(name) or name.endswith("."):
        raise ActionError(
            "El nombre solo puede llevar letras, números, puntos y guiones (sin espacios)."
        )
    return name


def clean_player_names(raw: object) -> dict[str, str]:
    if not isinstance(raw, dict):
        return {}
    return {
        pid: str(raw[pid]).strip()[:40]
        for pid in PLAYER_IDS
        if isinstance(raw.get(pid), str) and str(raw[pid]).strip()
    }


def import_video(
    source: Path,
    work_dir: Path,
    *,
    name: str | None,
    players: dict[str, str],
    chunk_seconds: int,
) -> dict[str, Any]:
    """Register ``source`` as a match, extract its sound and save the optional player names."""
    from padel.core.match import find_match_for

    work_dir.mkdir(parents=True, exist_ok=True)
    existing = find_match_for(work_dir, source)
    if existing is not None:
        return {"match": existing.name, "already": True}
    if name is not None:
        name = clean_match_name(name)
        if (work_dir / name).exists():
            raise ActionError("Ya hay un partido con ese nombre. Elige otro.")
    info, _ = ingest(
        source, work_dir, name=name, settings=ProxySettings(chunk_seconds=chunk_seconds)
    )
    match_dir = work_dir / info.name
    if not (match_dir / AUDIO_FILE).is_file():
        # the sound is only needed later, when processing: a failure here is not fatal
        with contextlib.suppress(OSError, ToolMissingError, ProbeError):
            extract_audio(source, match_dir / AUDIO_FILE)
    if players:
        (match_dir / NAMES_FILE).write_text(
            json.dumps(players, ensure_ascii=False), encoding="utf-8"
        )
    return {"match": info.name, "already": False}


def open_match_video(info: MatchInfo, match_dir: Path, videos_dir: Path) -> VideoSource:
    original = source_video(info, videos_dir)
    if original is not None:
        return OriginalVideo(original, info.source)
    if info.proxy is not None and (match_dir / info.proxy.file).is_file():
        return ProxyVideo(match_dir / info.proxy.file, info.proxy.digest)
    raise ActionError("No encuentro el vídeo original. Déjalo en la carpeta de vídeos.")


def calibration_key(info: MatchInfo, video: VideoSource) -> str:
    return info.proxy.digest if info.proxy is not None else video.digest()


def _load(work_dir: Path, name: str) -> tuple[Path, MatchInfo]:
    match_dir = work_dir / name
    info = load_match(match_dir) if match_dir.is_dir() else None
    if info is None:
        raise ActionError("No encuentro ese partido.")
    return match_dir, info


def prepare_calibration(
    work_dir: Path, videos_dir: Path, name: str, *, manual: bool = False
) -> dict[str, Any]:
    """Find the court by itself and get the frame on which the user marks points.

    If the automatic result is reliable (and ``manual`` is not asked) it is saved straight away.
    """
    match_dir, info = _load(work_dir, name)
    video = open_match_video(info, match_dir, videos_dir)
    key = calibration_key(info, video)
    frames = read_frames(video)
    background = median_frame(frames)
    found: dict[str, DetectedLine] = {}
    auto = None
    try:
        auto = calibrate_auto(frames, key, found)
    except (AutoCalibrationError, CalibrationError, ValueError):
        auto = None
    cv2.imwrite(str(match_dir / DEBUG_FILE), draw_detections(background, found))
    h, w = background.shape[:2]
    if auto is not None and not manual and (auto.confidence or 0) >= MIN_AUTO_CONFIDENCE:
        save_calibration(match_dir, auto, background)
        return {"auto_ok": True, "confidence": auto.confidence, "width": w, "height": h}

    cv2.imwrite(str(match_dir / FRAME_FILE), background, [cv2.IMWRITE_JPEG_QUALITY, 90])
    semi = "near_service" in found and "centre" in found
    order = SEMI_ORDER if semi else ORDER
    existing = load_calibration(match_dir)
    if existing is not None and existing.points:
        proposal: dict[KeypointName, Point] = dict(existing.points)
    elif auto is not None:
        proposal = proposed_points(auto)
    else:
        proposal = {}
    return {
        "auto_ok": False,
        "width": w,
        "height": h,
        "semi": semi,
        "order": [{"key": k, "label": KEYPOINT_LABELS[k]} for k in order],
        "proposal": {k: [p[0], p[1]] for k, p in proposal.items() if k in order},
    }


def clean_clicks(raw: object, size: tuple[int, int]) -> dict[KeypointName, Point]:
    """Validate points sent by the page: known names, finite numbers, inside the image."""
    if not isinstance(raw, dict):
        raise ActionError("Faltan los puntos.")
    w, h = size
    out: dict[KeypointName, Point] = {}
    for key, value in raw.items():
        if key not in KEYPOINTS:
            raise ActionError("Punto desconocido.")
        if not (isinstance(value, list) and len(value) == 2):
            raise ActionError("Punto no válido.")
        u, v = value
        if not all(isinstance(c, int | float) and math.isfinite(c) for c in (u, v)):
            raise ActionError("Punto no válido.")
        if not (-0.02 * w <= u <= 1.02 * w and -0.02 * h <= v <= 1.02 * h):
            raise ActionError("Un punto queda fuera de la imagen.")
        out[key] = (float(u), float(v))
    return out


def save_clicks(work_dir: Path, videos_dir: Path, name: str, raw_points: object) -> dict[str, Any]:
    """Calibrate with the points marked on the page and save the result."""
    match_dir, info = _load(work_dir, name)
    video = open_match_video(info, match_dir, videos_dir)
    key = calibration_key(info, video)
    frames = read_frames(video)
    background = median_frame(frames)
    h, w = background.shape[:2]
    clicks = clean_clicks(raw_points, (w, h))
    if len(clicks) < MIN_MANUAL_POINTS:
        raise ActionError("Marca al menos 4 puntos.")
    calibration = None
    method_note = ""
    if set(clicks) == set(SEMI_ORDER):
        found: dict[str, DetectedLine] = {}
        try:
            semi = calibrate_semi(frames, clicks, key, found, None)
        except (AutoCalibrationError, CalibrationError, ValueError):
            semi = None
        if semi is not None and (semi.confidence or 0) > 0:
            calibration = semi
            method_note = "con las líneas detectadas y tus puntos"
    if calibration is None:
        try:
            calibration = calibrate_manual(clicks, (w, h), key)
        except (CalibrationError, ValueError) as exc:
            raise ActionError(f"Con esos puntos no sale una pista válida: {exc}") from None
        method_note = "a mano"
    save_calibration(match_dir, calibration, background)
    result: dict[str, Any] = {"message": f"Pista calibrada {method_note}."}
    if calibration.max_reprojection_fraction > WARN_REPROJECTION_FRACTION:
        result["warning"] = "Algún punto no encaja bien con la pista: revisa la imagen."
    return result
