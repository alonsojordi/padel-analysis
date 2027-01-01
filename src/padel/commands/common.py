"""Commands of the CLI (orchestration only)."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Annotated

import typer

from padel.config import ConfigError, Settings, load_settings
from padel.core.match import MatchInfo

if TYPE_CHECKING:
    from padel.video.frames import VideoSource

PARTNER_ALIKE_DISTANCE = 0.3  # colour distance below which partners are told apart badly
COLOUR_COHERENCE_WARN = 0.85  # below this the automatic colours are doubtful (ask the user)

ConfigOption = Annotated[
    Path | None,
    typer.Option(
        "--config",
        "-c",
        help="Ruta de padel.toml (por defecto, $PADEL_CONFIG o ./padel.toml).",
    ),
]


def _settings_or_exit(config: Path | None) -> Settings:
    try:
        return load_settings(config)
    except ConfigError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from None


def _video_or_exit(settings: Settings, match_dir: Path, info: MatchInfo) -> VideoSource:
    """The original video (T-81) or, for old matches without it, the lightweight copy."""
    from padel.core.match import source_video
    from padel.video.frames import OriginalVideo, ProxyVideo

    source = source_video(info, settings.paths.videos_dir)
    if source is not None:
        return OriginalVideo(source, info.source)
    if info.proxy is not None and (match_dir / info.proxy.file).is_file():
        return ProxyVideo(match_dir / info.proxy.file, info.proxy.digest)
    typer.echo(
        "No encuentro el vídeo original. Déjalo en la carpeta de vídeos o vuelve a importarlo.",
        err=True,
    )
    raise typer.Exit(code=1)


def _calibration_key(info: MatchInfo, video: VideoSource) -> str:
    """Calibrations made on the old copy stay valid: same frames, same pixels."""
    return info.proxy.digest if info.proxy is not None else video.digest()
