"""One short video clip per detected point (T-51), cut with FFmpeg.

Since T-81 the clips are cut from the original recording (scaled to 720p and, if HDR, converted
to normal colour); older matches may still use the lightweight proxy. Clips are silent and are
re-encoded so the cut is exact. A clip that
already exists is skipped, so an interrupted run resumes where it stopped.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path

from padel.points.segment import Point
from padel.video.probe import require_tool

CLIPS_DIR = "clips"
LEAD_S = 2.0  # seconds shown before the point starts
TAIL_S = 1.5  # and after it ends


class ClipError(RuntimeError):
    """FFmpeg could not cut a clip."""


def clip_name(number: int) -> str:
    return f"punto-{number:02d}.mp4"


def clip_window(point: Point, duration: float) -> tuple[float, float]:
    """Start and length of the clip in seconds, kept inside the video."""
    start = max(0.0, point.start - LEAD_S)
    end = min(duration, point.end + TAIL_S) if duration > 0 else point.end + TAIL_S
    return start, max(0.5, end - start)


def clip_command(
    ffmpeg: str,
    video: Path,
    target: Path,
    start: float,
    length: float,
    video_filter: str | None = None,
) -> list[str]:
    vf = ["-vf", video_filter] if video_filter else []
    return [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-ss", f"{start:.3f}", "-i", str(video), "-t", f"{length:.3f}",
        "-map", "0:v:0", "-an", "-map_metadata", "-1", *vf,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "26",
        "-movflags", "+faststart", str(target),
    ]  # fmt: skip


def make_clips(
    match_dir: Path,
    proxy: Path,
    points: list[Point],
    duration: float,
    progress: Callable[[int, int], None] | None = None,
    video_filter: str | None = None,
) -> list[Path]:
    """Cut one clip per point into ``<match>/clips``; returns the paths in point order."""
    ffmpeg = require_tool("ffmpeg")
    out = match_dir / CLIPS_DIR
    out.mkdir(exist_ok=True)
    paths: list[Path] = []
    for k, point in enumerate(points, 1):
        target = out / clip_name(k)
        if not target.is_file():
            start, length = clip_window(point, duration)
            tmp = out / f"punto-{k:02d}.tmp.mp4"
            result = subprocess.run(  # noqa: S603 - fixed arguments, no shell
                clip_command(ffmpeg, proxy, tmp, start, length, video_filter),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            if result.returncode != 0:
                last = (result.stderr.strip().splitlines() or ["sin detalle"])[-1]
                raise ClipError(f"FFmpeg no ha podido cortar el punto {k} ({last[:200]}).")
            tmp.replace(target)
        paths.append(target)
        if progress:
            progress(k, len(points))
    return paths
