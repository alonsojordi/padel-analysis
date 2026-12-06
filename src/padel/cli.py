"""Command line interface. Orchestration only: logic lives in the library packages."""

from __future__ import annotations

import typer

from padel import __version__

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


def main() -> None:
    """Entry point used by ``python -m padel``."""
    app()
