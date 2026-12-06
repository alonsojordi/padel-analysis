"""Command line interface. Orchestration only: logic lives in the library packages."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from padel import __version__
from padel.config import ConfigError, load_settings, missing_dirs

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


def main() -> None:
    """Entry point used by ``python -m padel``."""
    app()
