"""Clips cut when the user opens them in the review page (A3), not all at once.

Unlike the report clips these keep the sound (the hits help to find where a point starts) and
cover a window around the point, so its limits can be moved. They are cached in the match folder
and only the newest ones are kept.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from padel.video.clips import ClipError
from padel.video.probe import require_tool

REVIEW_CLIPS_DIR = "revision_clips"
MAX_WINDOW_S = 120.0
KEEP_CLIPS = 40


def window_name(start: float, end: float) -> str:
    return f"v_{round(start * 10):07d}_{round(end * 10):07d}.mp4"


def review_command(
    ffmpeg: str, video: Path, target: Path, start: float, length: float, vf: str | None
) -> list[str]:
    filt = ["-vf", vf] if vf else []
    return [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-ss", f"{start:.3f}", "-i", str(video), "-t", f"{length:.3f}",
        "-map", "0:v:0", "-map", "0:a:0?", "-map_metadata", "-1", *filt,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "28",
        "-c:a", "aac", "-b:a", "64k", "-movflags", "+faststart", str(target),
    ]  # fmt: skip


def cut_window(
    match_dir: Path, source: Path, start: float, end: float, duration: float, vf: str | None
) -> tuple[str, float, float]:
    """Cut ``[start, end]`` (kept inside the video and at most 2 min). Returns name and limits."""
    start = max(0.0, round(start, 1))
    end = min(duration, round(end, 1)) if duration > 0 else round(end, 1)
    end = min(end, start + MAX_WINDOW_S)
    if end - start < 1.0:
        raise ClipError("El tramo es demasiado corto.")
    out = match_dir / REVIEW_CLIPS_DIR
    out.mkdir(exist_ok=True)
    name = window_name(start, end)
    target = out / name
    if not target.is_file():
        ffmpeg = require_tool("ffmpeg")
        tmp = out / f"{name}.tmp.mp4"
        result = subprocess.run(  # noqa: S603 - fixed arguments, no shell
            review_command(ffmpeg, source, tmp, start, end - start, vf),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if result.returncode != 0:
            last = (result.stderr.strip().splitlines() or ["sin detalle"])[-1]
            raise ClipError(f"FFmpeg no ha podido cortar el tramo ({last[:200]}).")
        tmp.replace(target)
        _prune(out)
    return name, start, end


def _prune(folder: Path) -> None:
    clips = sorted(folder.glob("v_*.mp4"), key=lambda p: p.stat().st_mtime)
    for old in clips[:-KEEP_CLIPS]:
        old.unlink(missing_ok=True)
