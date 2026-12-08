"""Frames for analysis, read straight from a video (T-81).

Two sources behind one interface:

- :class:`OriginalVideo` reads the original recording through an FFmpeg pipe, already at the
  sampling rate, scaled to 720p and, for HDR recordings, tone-mapped to SDR. Frames are dropped
  and scaled *before* the costly tone mapping, so only the frames that are analysed pay for it.
  No full copy of the video is written.
- :class:`ProxyVideo` reads an existing lightweight copy (``proxy.mp4``) with OpenCV. Kept for
  matches imported before T-81 and for the synthetic tests.

Times are always seconds from the start of the video.
"""

from __future__ import annotations

import hashlib
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Protocol

import cv2
import numpy as np
import numpy.typing as npt

from padel.video.probe import VideoMeta, require_tool
from padel.video.proxy import has_filter

Image = npt.NDArray[np.uint8]

ANALYSIS_HEIGHT = 720
TONEMAP = (
    "zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,"
    "tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv"
)
READ_RECIPE = 1  # bump when the filter chain changes the pixels


class VideoError(Exception):
    """The video could not be read. The message contains no paths."""


class VideoSource(Protocol):
    """Anything that gives analysis frames (BGR, ``size`` pixels) at given times."""

    @property
    def size(self) -> tuple[int, int]: ...

    @property
    def duration(self) -> float: ...

    def digest(self) -> str: ...

    def window(self, start: float, length: float, fps: float) -> Iterator[tuple[float, Image]]:
        """Frames every ``1/fps`` s from ``start`` during ``length`` s, with their times."""
        ...

    def frame_at(self, t: float) -> Image | None: ...


def analysis_size(meta: VideoMeta, height: int = ANALYSIS_HEIGHT) -> tuple[int, int]:
    """(width, height) of the analysis frames: same as the proxy (even width, max ``height``)."""
    width, full_height = meta.display_size
    out_h = min(height, full_height)
    out_w = round(width * out_h / full_height / 2) * 2
    return out_w, out_h


def pipe_filter(meta: VideoMeta, fps: float | None, height: int, *, zscale: bool) -> str:
    """Drop frames, then scale, then (HDR only) tone-map, then BGR for OpenCV."""
    width, out_h = analysis_size(meta, height)
    parts = []
    if fps is not None:
        parts.append(f"fps={fps:g}:round=near")
    parts.append(f"scale={width}:{out_h}:flags=bicubic")
    if meta.is_hdr and zscale:
        parts.append(TONEMAP)
    parts.append("format=bgr24")
    return ",".join(parts)


def pipe_command(
    ffmpeg: str,
    source: Path,
    meta: VideoMeta,
    start: float,
    length: float | None,
    fps: float | None,
    height: int,
    *,
    zscale: bool,
    frames: int | None = None,
) -> list[str]:
    cmd = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin",
        "-ss", f"{max(start, 0.0):.3f}", "-i", str(source),
    ]  # fmt: skip
    if length is not None:
        cmd += ["-t", f"{length:.3f}"]
    cmd += ["-map", "0:v:0", "-an", "-sn", "-dn"]
    cmd += ["-vf", pipe_filter(meta, fps, height, zscale=zscale)]
    if frames is not None:
        cmd += ["-frames:v", str(frames)]
    cmd += ["-f", "rawvideo", "-pix_fmt", "bgr24", "pipe:1"]
    return cmd


def clip_filter(meta: VideoMeta, height: int = ANALYSIS_HEIGHT, *, zscale: bool) -> str:
    """Filter for point clips cut from the original: 720p, SDR, standard 8-bit colour."""
    width, out_h = analysis_size(meta, height)
    parts = [f"scale={width}:{out_h}:flags=bicubic"]
    if meta.is_hdr and zscale:
        parts.append(TONEMAP)
    parts.append("format=yuv420p")
    return ",".join(parts)


class OriginalVideo:
    """The original recording, read through FFmpeg (no copy on disk)."""

    def __init__(self, path: Path, meta: VideoMeta, height: int = ANALYSIS_HEIGHT) -> None:
        self.path = path
        self.meta = meta
        self.height = height
        self._size = analysis_size(meta, height)

    @property
    def size(self) -> tuple[int, int]:
        return self._size

    @property
    def duration(self) -> float:
        return self.meta.duration_s

    def digest(self) -> str:
        """Changes if the file, its size or the way frames are made changes."""
        key = f"{self.path.name}|{self.path.stat().st_size}|{self._size}|{READ_RECIPE}"
        return hashlib.sha256(key.encode()).hexdigest()[:16]

    def _stream(
        self, start: float, length: float | None, fps: float | None, frames: int | None = None
    ) -> Iterator[Image]:
        ffmpeg = require_tool("ffmpeg")
        cmd = pipe_command(
            ffmpeg,
            self.path,
            self.meta,
            start,
            length,
            fps,
            self.height,
            zscale=has_filter("zscale"),
            frames=frames,
        )
        width, height = self._size
        frame_bytes = width * height * 3
        proc = subprocess.Popen(  # noqa: S603 - fixed arguments, no shell
            cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE
        )
        stdout = proc.stdout
        if stdout is None:
            raise VideoError("No se ha podido leer el vídeo.")
        finished = False
        try:
            while True:
                data = stdout.read(frame_bytes)
                if len(data) < frame_bytes:
                    finished = True
                    break
                yield np.frombuffer(data, dtype=np.uint8).reshape(height, width, 3)
        finally:
            stdout.close()
            if proc.poll() is None and not finished:
                proc.kill()  # the reader stopped early: not an error
            stderr = proc.stderr.read() if proc.stderr else b""
            if proc.stderr:
                proc.stderr.close()
            code = proc.wait()
        if finished and code != 0:
            last = (stderr.decode("utf-8", "replace").strip().splitlines() or ["sin detalle"])[-1]
            raise VideoError(f"FFmpeg no ha podido leer el vídeo ({last[:200]}).")

    def window(self, start: float, length: float, fps: float) -> Iterator[tuple[float, Image]]:
        for k, image in enumerate(self._stream(start, length, fps)):
            yield start + k / fps, image

    def frame_at(self, t: float) -> Image | None:
        return next(iter(self._stream(t, None, None, frames=1)), None)


class ProxyVideo:
    """A lightweight copy made by ``padel ingest`` before T-81 (read with OpenCV)."""

    def __init__(self, path: Path, digest: str) -> None:
        self.path = path
        self._digest = digest
        cap = cv2.VideoCapture(str(path))
        try:
            if not cap.isOpened():
                raise VideoError("No se puede abrir la copia ligera del vídeo.")
            self.fps = cap.get(cv2.CAP_PROP_FPS) or 60.0
            self._frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            self._size = (
                int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
                int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
            )
        finally:
            cap.release()

    @property
    def size(self) -> tuple[int, int]:
        return self._size

    @property
    def duration(self) -> float:
        return self._frames / self.fps

    def digest(self) -> str:
        return self._digest

    def window(self, start: float, length: float, fps: float) -> Iterator[tuple[float, Image]]:
        step = max(round(self.fps / fps), 1)
        first = round(start * self.fps)
        last = min(round((start + length) * self.fps), self._frames)
        cap = cv2.VideoCapture(str(self.path))
        try:
            cap.set(cv2.CAP_PROP_POS_FRAMES, first)
            frame_no = first
            for target in range(first, last, step):
                while frame_no < target:
                    if not cap.grab():
                        return
                    frame_no += 1
                ok, frame = cap.read()
                frame_no += 1
                if not ok:
                    return
                yield target / self.fps, np.asarray(frame, dtype=np.uint8)
        finally:
            cap.release()

    def frame_at(self, t: float) -> Image | None:
        cap = cv2.VideoCapture(str(self.path))
        try:
            cap.set(cv2.CAP_PROP_POS_FRAMES, round(t * self.fps))
            ok, frame = cap.read()
            return np.asarray(frame, dtype=np.uint8) if ok else None
        finally:
            cap.release()
