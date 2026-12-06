"""Lightweight analysis copy ("proxy") of a source video, made with FFmpeg.

The proxy is H.264, at most 720 px high, SDR (HDR sources are tone-mapped so white court
lines keep their contrast), constant frame rate, without audio or metadata (no GPS).
It is encoded in chunks so an interruption loses at most one chunk.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from collections.abc import Callable
from functools import cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from padel.video.probe import VideoMeta, require_tool

PROXY_NAME = "proxy.mp4"
PARTS_DIR = "proxy_parts"


class ProxyError(Exception):
    """FFmpeg failed. The message contains no paths."""


class ProxySettings(BaseModel):
    model_config = ConfigDict(frozen=True)

    height: int = 720
    crf: int = 23
    preset: str = "veryfast"
    keyframe_s: float = 1.0
    chunk_seconds: int = 60
    recipe_version: int = 1

    def digest(self, meta: VideoMeta) -> str:
        payload = json.dumps(
            {"settings": self.model_dump(), "hdr": meta.is_hdr, "fps": output_fps(meta)},
            sort_keys=True,
        )
        return hashlib.sha256(payload.encode()).hexdigest()[:16]


def output_fps(meta: VideoMeta) -> int:
    """Constant output frame rate: the source rate rounded (59.97 -> 60)."""
    return max(1, round(meta.fps))


@cache
def has_filter(name: str) -> bool:
    ffmpeg = require_tool("ffmpeg")
    out = subprocess.run(  # noqa: S603
        [ffmpeg, "-hide_banner", "-filters"], capture_output=True, text=True, check=False
    ).stdout
    return any(line.split()[1:2] == [name] for line in out.splitlines() if line.strip())


def video_filter(meta: VideoMeta, settings: ProxySettings, *, zscale: bool) -> str:
    """FFmpeg filter chain: optional HDR->SDR tone mapping, then scale to proxy height."""
    scale = f"scale=-2:{min(settings.height, meta.display_size[1])}:flags=bicubic"
    if meta.is_hdr and zscale:
        tonemap = (
            "zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,"
            "tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p"
        )
        return f"{tonemap},{scale}"
    return f"{scale},format=yuv420p"


def chunk_command(
    ffmpeg: str,
    source: Path,
    target: Path,
    meta: VideoMeta,
    settings: ProxySettings,
    start_frame: int,
    frames: int,
    *,
    zscale: bool,
) -> list[str]:
    fps = output_fps(meta)
    return [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-ss", f"{start_frame / fps:.6f}",
        "-i", str(source),
        "-map", "0:v:0", "-an", "-sn", "-dn",
        "-map_metadata", "-1", "-map_chapters", "-1",
        "-vf", video_filter(meta, settings, zscale=zscale),
        "-fps_mode", "cfr", "-r", str(fps),
        "-frames:v", str(frames),
        "-c:v", "libx264", "-preset", settings.preset, "-crf", str(settings.crf),
        "-g", str(max(1, round(fps * settings.keyframe_s))),
        "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
        "-movflags", "+faststart",
        str(target),
    ]  # fmt: skip


def _run(cmd: list[str], on_frame: Callable[[int], None] | None = None) -> None:
    """Run FFmpeg; if ``on_frame`` is given, report encoded frames as they happen."""
    if on_frame is not None:
        cmd = [*cmd[:-1], "-progress", "pipe:1", "-nostats", cmd[-1]]
    with subprocess.Popen(  # noqa: S603
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    ) as proc:
        for line in proc.stdout or ():
            if on_frame is not None and line.startswith("frame="):
                value = line.split("=", 1)[1].strip()
                if value.isdigit():
                    on_frame(int(value))
        stderr = proc.stderr.read() if proc.stderr else ""
        returncode = proc.wait()
    if returncode != 0:
        last = (stderr.strip().splitlines() or ["sin detalle"])[-1]
        raise ProxyError(f"FFmpeg ha fallado al crear la copia ligera ({last[:200]}).")


def make_proxy(
    source: Path,
    match_dir: Path,
    meta: VideoMeta,
    settings: ProxySettings | None = None,
    progress: Callable[[int, int], None] | None = None,
) -> Path:
    """Create ``match_dir/proxy.mp4``. Finished chunks are kept if interrupted.

    ``progress(done, total)`` is called with output frames, several times per second.
    """
    settings = settings or ProxySettings()
    ffmpeg = require_tool("ffmpeg")
    zscale = has_filter("zscale")
    fps = output_fps(meta)
    total_frames = max(1, int(meta.duration_s * fps))
    per_chunk = settings.chunk_seconds * fps
    n_chunks = -(-total_frames // per_chunk)
    digest = settings.digest(meta)

    parts = match_dir / PARTS_DIR / digest
    parts.mkdir(parents=True, exist_ok=True)
    names: list[str] = []
    for i in range(n_chunks):
        name = f"{i:05d}.mp4"
        names.append(name)
        final = parts / name
        start = i * per_chunk
        frames = min(per_chunk, total_frames - start)
        if not final.exists():
            tmp = parts / f"{i:05d}.tmp.mp4"
            cmd = chunk_command(ffmpeg, source, tmp, meta, settings, start, frames, zscale=zscale)

            def on_frame(done: int, start: int = start, frames: int = frames) -> None:
                if progress:
                    progress(start + min(done, frames), total_frames)

            _run(cmd, on_frame if progress else None)
            tmp.replace(final)
        if progress:
            progress(start + frames, total_frames)

    listing = parts / "concat.txt"
    listing.write_text("".join(f"file '{n}'\n" for n in names), encoding="utf-8")
    target = match_dir / PROXY_NAME
    tmp_target = match_dir / "proxy.tmp.mp4"
    _run([
        ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-f", "concat", "-safe", "0", "-i", str(listing),
        "-c", "copy", "-movflags", "+faststart", str(tmp_target),
    ])  # fmt: skip
    tmp_target.replace(target)
    shutil.rmtree(match_dir / PARTS_DIR, ignore_errors=True)
    return target
