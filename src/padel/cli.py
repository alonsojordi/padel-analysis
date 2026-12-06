"""Command line interface. Orchestration only: logic lives in the library packages."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from padel import __version__
from padel.cli_progress import progress_bar
from padel.config import ConfigError, Settings, load_settings, missing_dirs
from padel.core.match import MATCH_FILE, ingest, list_videos, load_match
from padel.court.calibration import run_calibration
from padel.court.homography import CalibrationError
from padel.models.download import DownloadError, download, is_installed
from padel.models.registry import REGISTRY, ModelSpec
from padel.video.probe import ProbeError, ToolMissingError
from padel.video.proxy import ProxyError, ProxySettings

app = typer.Typer(
    name="padel",
    help="Análisis local de vídeos de pádel (v0). Los vídeos nunca salen de este ordenador.",
    no_args_is_help=True,
    add_completion=False,
)


@app.callback()
def _root() -> None:
    """Análisis local de vídeos de pádel (v0). Los vídeos nunca salen de este ordenador."""


@app.command()
def version() -> None:
    """Muestra la versión instalada."""
    typer.echo(f"padel {__version__}")


config_app = typer.Typer(help="Configuración (padel.toml).", no_args_is_help=True)
app.add_typer(config_app, name="config")

ConfigOption = Annotated[
    Path | None,
    typer.Option(
        "--config",
        "-c",
        help="Ruta de padel.toml (por defecto, $PADEL_CONFIG o ./padel.toml).",
    ),
]


@config_app.command("check")
def config_check(config: ConfigOption = None) -> None:
    """Valida padel.toml y comprueba que las carpetas estén fuera del repositorio."""
    try:
        settings = load_settings(config)
    except ConfigError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from None
    typer.echo("padel.toml es válido. Las carpetas están fuera del repositorio.")
    for key in missing_dirs(settings):
        typer.echo(f"Aviso: la carpeta paths.{key} todavía no existe.")


models_app = typer.Typer(help="Pesos de los modelos (registro, descarga y verificación).")
app.add_typer(models_app, name="models")


def _settings_or_exit(config: Path | None) -> Settings:
    try:
        return load_settings(config)
    except ConfigError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from None


def _select(names: list[str] | None) -> list[ModelSpec]:
    if not names:
        return list(REGISTRY)
    known = {spec.name: spec for spec in REGISTRY}
    unknown = [n for n in names if n not in known]
    if unknown:
        typer.echo(f"Error: modelos desconocidos: {', '.join(unknown)}", err=True)
        raise typer.Exit(code=1)
    return [known[n] for n in names]


@models_app.command("list")
def models_list(config: ConfigOption = None) -> None:
    """Lista los modelos registrados, su licencia y si están descargados y verificados."""
    if not REGISTRY:
        typer.echo("El registro de modelos está vacío (el detector se elige en T-04).")
        return
    settings = _settings_or_exit(config)
    for spec in REGISTRY:
        state = "instalado" if is_installed(spec, settings.paths.models_dir) else "pendiente"
        typer.echo(f"{spec.name} {spec.version}  [{spec.licence}]  {state}  - {spec.purpose}")


@models_app.command("download")
def models_download(
    names: Annotated[list[str] | None, typer.Argument(help="Modelos (por defecto, todos).")] = None,
    config: ConfigOption = None,
    force: Annotated[bool, typer.Option(help="Descargar aunque ya esté verificado.")] = False,
) -> None:
    """Descarga los pesos y verifica su SHA-256. Única operación con acceso a la red."""
    specs = _select(names)
    if not specs:
        typer.echo("El registro de modelos está vacío: no hay nada que descargar.")
        return
    settings = _settings_or_exit(config)
    failed = False
    for spec in specs:
        try:
            download(spec, settings.paths.models_dir, force=force)
        except DownloadError as exc:
            typer.echo(f"Error: {exc}", err=True)
            failed = True
        else:
            typer.echo(f"{spec.name}: descargado y verificado (SHA-256).")
    if failed:
        raise typer.Exit(code=1)


@app.command("ingest")
def ingest_command(
    video: Annotated[
        Path | None,
        typer.Argument(help="Vídeo a importar. Sin él, importa los vídeos nuevos de videos_dir."),
    ] = None,
    name: Annotated[
        str | None, typer.Option("--nombre", help="Nombre del partido (por defecto, la fecha).")
    ] = None,
    config: ConfigOption = None,
) -> None:
    """Importa un vídeo: lee sus datos y crea una copia ligera para analizar."""
    settings = _settings_or_exit(config)
    if video is not None:
        videos = [video]
    elif settings.paths.videos_dir.is_dir():
        videos = list_videos(settings.paths.videos_dir)
    else:
        videos = []
    if not videos:
        typer.echo("No hay vídeos que importar.")
        return
    if name and len(videos) > 1:
        typer.echo("Error: --nombre solo se puede usar con un vídeo.", err=True)
        raise typer.Exit(code=1)

    proxy_settings = ProxySettings(chunk_seconds=settings.processing.chunk_seconds)
    work_dir = settings.paths.work_dir
    work_dir.mkdir(parents=True, exist_ok=True)
    failed = False
    for path in videos:
        typer.echo(f"{path.name}:")

        try:
            with progress_bar("Creando copia ligera") as report:
                info, created = ingest(
                    path, work_dir, name=name, settings=proxy_settings, progress=report
                )
        except (ToolMissingError, ProbeError, ProxyError, OSError) as exc:
            typer.echo(f"  Error: {exc}", err=True)
            failed = True
            continue
        state = "importado" if created else "ya estaba importado"
        hdr = ", HDR convertido a color normal" if info.source.is_hdr else ""
        typer.echo(
            f"  {state} como '{info.name}' ({info.source.duration_s / 60:.1f} min, "
            f"{info.proxy.height}p a {info.proxy.fps} fps{hdr})"
        )
    if failed:
        raise typer.Exit(code=1)


@app.command("calibrate")
def calibrate_command(
    match: Annotated[
        str | None,
        typer.Argument(help="Partido (nombre de su carpeta). Sin él, calibra los pendientes."),
    ] = None,
    manual: Annotated[bool, typer.Option("--manual", help="Marcar los puntos a mano.")] = False,
    again: Annotated[bool, typer.Option("--repetir", help="Volver a calibrar.")] = False,
    config: ConfigOption = None,
) -> None:
    """Calibra la pista: automática si es posible y, si no, marcando puntos a mano."""
    settings = _settings_or_exit(config)
    work_dir = settings.paths.work_dir
    if match is not None:
        names = [match]
    elif work_dir.is_dir():
        names = sorted(p.parent.name for p in work_dir.glob(f"*/{MATCH_FILE}"))
    else:
        names = []
    if not names:
        typer.echo("No hay partidos importados. Usa primero: padel ingest")
        return

    from padel.court.manual_ui import mark_points

    failed = False
    for name in names:
        match_dir = work_dir / name
        info = load_match(match_dir)
        if info is None:
            typer.echo(f"{name}: no es un partido importado.", err=True)
            failed = True
            continue
        try:
            with progress_bar("Calibrando pista") as report:
                outcome = run_calibration(
                    match_dir,
                    match_dir / info.proxy.file,
                    info.proxy.digest,
                    manual=manual,
                    force=again,
                    mark_points=mark_points if manual else None,
                    progress=report,
                )
        except (CalibrationError, OSError) as exc:
            typer.echo(f"{name}: Error: {exc}", err=True)
            failed = True
            continue
        typer.echo(f"{name}: {outcome.message}.")
        if outcome.overlay is not None:
            typer.echo(f"  Comprueba que la pista dibujada encaja: {outcome.overlay}")
        if outcome.calibration is None:
            failed = True
    if failed:
        raise typer.Exit(code=1)


def main() -> None:
    """Entry point used by ``python -m padel``."""
    app()
