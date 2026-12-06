"""Read video metadata with ``ffprobe`` (external binary, never linked)."""

from __future__ import annotations

import json
import shutil
import subprocess
from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

HDR_TRANSFERS = frozenset({"arib-std-b67", "smpte2084"})  # HLG, PQ


class ToolMissingError(Exception):
    """FFmpeg or ffprobe is not installed or not on the PATH."""


class ProbeError(Exception):
    """The file could not be read as a video. The message contains no paths."""


class VideoMeta(BaseModel):
    """What the pipeline needs to know about a source video. No GPS or device tags."""

    model_config = ConfigDict(frozen=True)

    duration_s: float
    width: int
    height: int
    fps: float
    frame_count: int | None
    codec: str
    pix_fmt: str | None
    color_transfer: str | None
    rotation_deg: int
    created_at: datetime | None

    @property
    def is_hdr(self) -> bool:
        return self.color_transfer in HDR_TRANSFERS

    @property
    def display_size(self) -> tuple[int, int]:
        """(width, height) after applying the rotation."""
        if self.rotation_deg % 180:
            return self.height, self.width
        return self.width, self.height


def require_tool(name: str) -> str:
    path = shutil.which(name)
    if path is None:
        raise ToolMissingError(
            f"No se encuentra '{name}'. Instala FFmpeg y añádelo al PATH "
            "(https://ffmpeg.org/download.html)."
        )
    return path


def _fps(stream: dict[str, Any]) -> float:
    for key in ("avg_frame_rate", "r_frame_rate"):
        value = stream.get(key)
        if value and value != "0/0":
            frac = Fraction(value)
            if frac > 0:
                return float(frac)
    raise ProbeError("El vídeo no indica sus fotogramas por segundo.")


def _rotation(stream: dict[str, Any]) -> int:
    for side in stream.get("side_data_list", []):
        if "rotation" in side:
            return round(float(side["rotation"])) % 360
    tag = stream.get("tags", {}).get("rotate")
    return int(tag) % 360 if tag else 0


def _created_at(fmt: dict[str, Any], stream: dict[str, Any]) -> datetime | None:
    for tags in (fmt.get("tags", {}), stream.get("tags", {})):
        raw = tags.get("creation_time")
        if raw:
            try:
                parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            except ValueError:
                continue
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    return None


def parse_probe(data: dict[str, Any]) -> VideoMeta:
    """Build :class:`VideoMeta` from ``ffprobe -show_format -show_streams`` JSON."""
    streams = [s for s in data.get("streams", []) if s.get("codec_type") == "video"]
    streams = [s for s in streams if not s.get("disposition", {}).get("attached_pic")]
    if not streams:
        raise ProbeError("El archivo no contiene una pista de vídeo.")
    stream = streams[0]
    fmt = data.get("format", {})
    duration = stream.get("duration") or fmt.get("duration")
    if duration is None:
        raise ProbeError("El vídeo no indica su duración.")
    frames = stream.get("nb_frames")
    return VideoMeta(
        duration_s=float(duration),
        width=int(stream["width"]),
        height=int(stream["height"]),
        fps=_fps(stream),
        frame_count=int(frames) if frames and str(frames).isdigit() else None,
        codec=str(stream.get("codec_name", "desconocido")),
        pix_fmt=stream.get("pix_fmt"),
        color_transfer=stream.get("color_transfer"),
        rotation_deg=_rotation(stream),
        created_at=_created_at(fmt, stream),
    )


def probe(video: Path) -> VideoMeta:
    """Run ffprobe on ``video``."""
    ffprobe = require_tool("ffprobe")
    result = subprocess.run(  # noqa: S603 - fixed arguments, no shell
        [ffprobe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", video],
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        raise ProbeError("ffprobe no ha podido leer el vídeo.")
    return parse_probe(json.loads(result.stdout))
