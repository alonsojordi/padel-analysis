"""The stages of processing a match, as plain functions (no CLI, no printing).

``padel process`` / ``metrics`` / ``points`` / ``report`` and the web both call these, so the
command line and the web always do the same thing. Each stage resumes: what is already computed
and unchanged is skipped (chunks with a checkpoint, files that exist).
"""

from __future__ import annotations

import contextlib
import json
import os
import platform
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from padel.config import Settings
from padel.core.match import MatchInfo, load_match, source_video
from padel.core.start import load_start
from padel.core.timing import PROFILE_FILE, Timings
from padel.court.calibration import Calibration, load_calibration
from padel.metrics.physical import (
    compute_metrics,
    find_pairs,
    flipped_points,
    real_points,
    summary_text,
)
from padel.metrics.positions import build_positions, load_positions, save_positions
from padel.players import who
from padel.players.detect_stage import DetectSettings, run_detect
from padel.players.identity import PLAYER_IDS
from padel.players.track_stage import Tracks, load_tracks, run_track
from padel.points.audio import AUDIO_FILE, extract_audio, load_hits
from padel.points.review import effective_points, has_review
from padel.points.segment import Point, find_points, save_points, smooth_activity
from padel.points.windows import covered, play_windows, windows_digest
from padel.report.heatmap import write_map
from padel.report.html import write_report
from padel.video.clips import CLIPS_DIR, ClipError, make_clips
from padel.video.frames import OriginalVideo, ProxyVideo, VideoSource, clip_filter
from padel.video.probe import ToolMissingError
from padel.video.proxy import PROXY_NAME, has_filter
from padel.video.review_clip import cut_window
from padel.vision.detector import backend_name, open_detector

Progress = Callable[[int, int], None]
DETECTOR_FILE = "rfdetr-nano.onnx"
CLIPS_SIGNATURE = "puntos.firma"  # which points the numbered clips were cut for


class PipelineError(Exception):
    """A stage cannot run. The message is in Spanish, safe to show and without paths."""


def open_match_video(videos_dir: Path, match_dir: Path, info: MatchInfo) -> VideoSource:
    """The original video (T-81) or, for old matches without it, the lightweight copy."""
    original = source_video(info, videos_dir)
    if original is not None:
        return OriginalVideo(original, info.source)
    if info.proxy is not None and (match_dir / info.proxy.file).is_file():
        return ProxyVideo(match_dir / info.proxy.file, info.proxy.digest)
    raise PipelineError(
        "No encuentro el vídeo original. Déjalo en la carpeta de vídeos o vuelve a importarlo."
    )


def calibration_key(info: MatchInfo, video: VideoSource) -> str:
    """Calibrations made on the old copy stay valid: same frames, same pixels."""
    return info.proxy.digest if info.proxy is not None else video.digest()


def _need_calibrated(settings: Settings, match: str) -> tuple[Path, MatchInfo, Calibration]:
    match_dir = settings.paths.work_dir / match
    info = load_match(match_dir)
    calibration = load_calibration(match_dir) if info else None
    if info is None or calibration is None:
        raise PipelineError("Importa y calibra antes el partido: padel ingest y padel calibrate")
    return match_dir, info, calibration


def check_ready_to_process(settings: Settings, match: str) -> None:
    """Fail early (before queueing) if something needed to detect players is missing."""
    match_dir, info, _ = _need_calibrated(settings, match)
    if not (settings.paths.models_dir / DETECTOR_FILE).is_file():
        raise PipelineError(f"Falta el detector ({DETECTOR_FILE}). Ver scripts/export_rfdetr.py")
    open_match_video(settings.paths.videos_dir, match_dir, info)


@dataclass(frozen=True)
class DetectOutcome:
    tracks: Tracks
    video: VideoSource
    computed: int  # chunks (re)computed in this run
    elapsed_s: float
    minutes: float
    play_fraction: float | None  # None = whole video analysed (no sound)


def detect_and_track(
    settings: Settings,
    match: str,
    progress: Progress | None = None,
    overrides: dict[str, float] | None = None,
) -> DetectOutcome:
    """Find the players (detector) and follow them (T-21). Heavy stage; resumable by chunk."""
    match_dir, info, calibration = _need_calibrated(settings, match)
    model_file = settings.paths.models_dir / DETECTOR_FILE
    if not model_file.is_file():
        raise PipelineError(f"Falta el detector ({DETECTOR_FILE}). Ver scripts/export_rfdetr.py")
    started = time.perf_counter()
    timings = Timings()
    proc = settings.processing
    video = open_match_video(settings.paths.videos_dir, match_dir, info)
    windows = None
    if proc.only_play:
        with timings.measure("buscar_juego_audio"):
            wav = match_dir / AUDIO_FILE
            original = source_video(info, settings.paths.videos_dir)
            if not wav.is_file() and original is not None:
                with contextlib.suppress(OSError):
                    extract_audio(original, wav)
            if wav.is_file():
                windows = play_windows(load_hits(wav), video.duration)
    with timings.measure("abrir_detector"):
        detector = open_detector(model_file, "rfdetr", proc.threads, proc.detector_backend)
    detector.timings = timings
    detect_settings = DetectSettings(
        detector="rfdetr-nano",
        tiled=True,
        player_fps=proc.player_fps,
        chunk_seconds=proc.chunk_seconds,
        source_fps=info.proxy.fps if info.proxy is not None else round(info.source.fps),
        proxy_digest=video.digest(),
        windows=windows_digest(windows) if windows is not None else "",
    )
    computed = run_detect(
        match_dir,
        video,
        calibration.homography,
        detector,
        detect_settings,
        progress,
        windows=windows,
        timings=timings,
    )
    with timings.measure("seguimiento"):
        tracks = run_track(match_dir, calibration.homography, overrides or {})
    minutes = video.duration / 60
    elapsed = time.perf_counter() - started
    fraction = covered(windows, video.duration) if windows is not None else None
    timings.save(
        match_dir / PROFILE_FILE,
        minutes,
        {
            "cpu": platform.processor(),
            "nucleos_logicos": os.cpu_count(),
            "fps": proc.player_fps,
            "motor": backend_name(detector),
            "lectura": type(video).__name__,
            "solo_juego": windows is not None,
            "fraccion_analizada": round(fraction, 3) if fraction is not None else 1.0,
            "bloques_calculados": computed,
            "total_s": round(elapsed, 1),
            "total_min_por_min": round(elapsed / 60 / minutes, 3) if minutes else 0.0,
        },
    )
    return DetectOutcome(tracks, video, computed, elapsed, minutes, fraction)


def compute_match_metrics(settings: Settings, match: str, progress: Progress | None = None) -> str:
    """Positions, distances and heat maps (T-30 to T-32). Returns the summary text."""
    match_dir = settings.paths.work_dir / match
    info = load_match(match_dir)
    tracks = load_tracks(match_dir) if info else None
    if info is None or tracks is None:
        raise PipelineError("Procesa antes el partido: padel process")
    out = match_dir / "heatmaps"
    pos = build_positions(tracks, load_start(match_dir))
    save_positions(match_dir, pos)
    result = compute_metrics(pos)
    jobs = len(PLAYER_IDS) * 2 + 2 * 2
    done = 0
    for kind, label, points in (
        ("real", "visto desde la cámara", real_points),
        ("giro", "girado por lado", flipped_points),
    ):
        for i, pid in enumerate(PLAYER_IDS):
            x, y = points(pos, i)
            write_map(out / f"{pid}_{kind}.jpg", x, y, f"{pid} · {label}")
            done += 1
            if progress:
                progress(done, jobs)
        for a, b in find_pairs(pos):
            ia, ib = PLAYER_IDS.index(a), PLAYER_IDS.index(b)
            xa, ya = points(pos, ia)
            xb, yb = points(pos, ib)
            write_map(
                out / f"{a}-{b}_{kind}.jpg",
                np.concatenate([xa, xb]),
                np.concatenate([ya, yb]),
                f"{a} y {b} · {label}",
            )
            done += 1
            if progress:
                progress(done, jobs)
    text = summary_text(result)
    (match_dir / "metrics.txt").write_text(text, encoding="utf-8")
    return text


def find_match_points(settings: Settings, match: str) -> tuple[list[Point], bool]:
    """Start and end of every point (T-40). Returns ``(points, had_audio)``."""
    match_dir = settings.paths.work_dir / match
    pos = load_positions(match_dir)
    if pos is None:
        raise PipelineError("Calcula antes las posiciones: padel metrics")
    hits = None
    info = load_match(match_dir)
    wav = match_dir / AUDIO_FILE
    if info is not None and not wav.is_file():
        source = settings.paths.videos_dir / info.source_file
        if source.is_file():
            with contextlib.suppress(OSError):
                extract_audio(source, wav)
    if wav.is_file():
        hits = load_hits(wav)
    first = load_start(match_dir)
    found = [p for p in find_points(pos, hits) if p.start >= first]
    save_points(match_dir, found)
    act = smooth_activity(pos)
    rows = ["t,actividad"] + [f"{t:.1f},{a:.2f}" for t, a in zip(pos.t, act, strict=True)]
    (match_dir / "activity.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    return found, hits is not None


def _drop_stale_clips(match_dir: Path, points: list[Point]) -> None:
    """Clips are numbered by position: if the points changed, the old clips are wrong."""
    clips = match_dir / CLIPS_DIR
    signature = json.dumps([[round(p.start, 2), round(p.end, 2)] for p in points])
    mark = clips / CLIPS_SIGNATURE
    known = mark.is_file()
    # Clips made before any review have no mark: they are trusted unless a review exists now.
    changed = (known and mark.read_text(encoding="utf-8") != signature) or (
        not known and has_review(match_dir)
    )
    if clips.is_dir() and changed:
        for old in clips.glob("punto-*.mp4"):
            old.unlink()
    clips.mkdir(exist_ok=True)
    mark.write_text(signature, encoding="utf-8")


@dataclass(frozen=True)
class ReportOutcome:
    path: Path
    clip_warning: str | None  # clips could not be made; the report was written without them


def build_report(
    settings: Settings, match: str, progress: Progress | None = None, clips: bool = True
) -> ReportOutcome:
    """One clip per point and ``report.html`` in the match folder."""
    match_dir = settings.paths.work_dir / match
    info = load_match(match_dir)
    if info is None:
        raise PipelineError("Calcula antes las métricas: padel metrics")
    points = effective_points(match_dir)  # reviewed points if the user reviewed them
    if points is not None:
        _drop_stale_clips(match_dir, points)
    original = source_video(info, settings.paths.videos_dir)
    proxy = match_dir / PROXY_NAME
    clip_source = original or (proxy if proxy.is_file() else None)
    warning: str | None = None
    if clips and points and clip_source is not None:
        vf = clip_filter(info.source, zscale=has_filter("zscale")) if original else None
        try:
            make_clips(match_dir, clip_source, points, info.source.duration_s, progress, vf)
        except (ClipError, ToolMissingError) as exc:
            warning = str(exc)
    path = write_report(match_dir, match, points)
    if path is None:
        raise PipelineError("Calcula antes las métricas: padel metrics")
    return ReportOutcome(path, warning)


def prepare_who(settings: Settings, match: str) -> int:
    """Pictures for "who is who" (A2). Returns how many were made."""
    match_dir, info, _ = _need_calibrated(settings, match)
    tracks = load_tracks(match_dir)
    if tracks is None:
        raise PipelineError("Procesa antes el partido: padel process")
    video = open_match_video(settings.paths.videos_dir, match_dir, info)
    return who.prepare(match_dir, tracks, video, load_start(match_dir))


def cut_review_clip(settings: Settings, match: str, start: float, end: float) -> dict[str, object]:
    """Cut a window of the match for the review page. Returns its file and limits."""
    match_dir = settings.paths.work_dir / match
    info = load_match(match_dir)
    if info is None:
        raise PipelineError("No encuentro ese partido.")
    original = source_video(info, settings.paths.videos_dir)
    proxy = match_dir / PROXY_NAME
    source = original or (proxy if proxy.is_file() else None)
    if source is None:
        raise PipelineError("No encuentro el vídeo original. Déjalo en la carpeta de vídeos.")
    vf = clip_filter(info.source, zscale=has_filter("zscale")) if original else None
    try:
        name, a, b = cut_window(match_dir, source, start, end, info.source.duration_s, vf)
    except (ClipError, ToolMissingError) as exc:
        raise PipelineError(str(exc)) from None
    return {"file": name, "start": a, "end": b}


def track_ball_in_points(
    settings: Settings,
    match: str,
    fps: float,
    progress: Callable[[int, int], None] | None = None,
    limit_s: float | None = None,
    engine: str = "hybrid",
) -> dict[str, object]:
    """B1: follow the ball only inside the points (reviewed if available).

    ``limit_s`` keeps only the first points that add up to that many seconds (for measuring).
    """
    from padel.ball.points_stage import MARGIN_S, track_points
    from padel.ball.stage import BallMethodError, make_tracker

    match_dir = settings.paths.work_dir / match
    info = load_match(match_dir)
    if info is None:
        raise PipelineError("No encuentro ese partido.")
    points = effective_points(match_dir)
    if not points:
        raise PipelineError("Faltan los puntos del partido: procésalo antes.")
    spans = [(p.start, p.end) for p in points]
    if limit_s is not None:
        kept: list[tuple[float, float]] = []
        total = 0.0
        for a, b in spans:
            if total >= limit_s:
                break
            kept.append((a, b))
            total += b - a + 2 * MARGIN_S
        spans = kept
    try:
        tracker = make_tracker("tracknet", settings.paths.models_dir, engine)
    except BallMethodError as exc:
        raise PipelineError(str(exc)) from None
    video = open_match_video(settings.paths.videos_dir, match_dir, info)
    model = settings.paths.models_dir / "tracknet-v3.onnx"
    tag = f"{model.name}:{model.stat().st_size}:{engine}"
    return track_points(match_dir, video, spans, tracker, fps, tag, progress)


def check_ball_ready(settings: Settings, match: str) -> None:
    """Can the ball be followed in this match? Raises ``PipelineError`` with the reason."""
    match_dir = settings.paths.work_dir / match
    if load_match(match_dir) is None:
        raise PipelineError("No encuentro ese partido.")
    if not effective_points(match_dir):
        raise PipelineError("Faltan los puntos del partido: procésalo antes.")
    if not (settings.paths.models_dir / "tracknet-v3.onnx").is_file():
        raise PipelineError("Falta el modelo de la bola (tracknet-v3.onnx).")


def find_match_shots(settings: Settings, match: str) -> dict[str, object]:
    """B2: hits and hitters inside the points (reviewed ones if there is a review)."""
    from padel.shots.stage import run_shots

    match_dir = settings.paths.work_dir / match
    pos = load_positions(match_dir)
    calibration = load_calibration(match_dir)
    points = effective_points(match_dir)
    if pos is None or calibration is None or not points:
        raise PipelineError("Faltan las posiciones o los puntos del partido: procésalo antes.")
    return run_shots(
        match_dir, [(p.start, p.end) for p in points], match_dir / AUDIO_FILE, pos,
        calibration.homography,
    )  # fmt: skip
