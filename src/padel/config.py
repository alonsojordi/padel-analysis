"""Load and validate ``padel.toml``.

Error messages name the offending setting, never the full path: paths on Windows usually
contain the user's name, and errors must not leak personal data (see CLAUDE.md).
"""

from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

CONFIG_ENV_VAR = "PADEL_CONFIG"
DEFAULT_CONFIG_NAME = "padel.toml"

PathKey = Literal["videos_dir", "work_dir", "models_dir"]


class ConfigError(Exception):
    """Invalid or missing configuration. The message is safe to show and log."""


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class PathsConfig(_Section):
    videos_dir: Path
    work_dir: Path
    models_dir: Path


class ProcessingConfig(_Section):
    player_fps: float = Field(default=10, gt=0, le=120)
    chunk_seconds: int = Field(default=60, ge=5, le=3600)
    detector_input: int = Field(default=640, ge=128, le=2048, multiple_of=32)
    threads: int = Field(default=0, ge=0, le=256)
    # T-82: analyse only the play found in the audio (warm-up, breaks and long pauses skipped)
    only_play: bool = True
    # T-84: auto = integrated Intel graphics + CPU when available, else CPU; or cpu / hybrid
    detector_backend: Literal["auto", "cpu", "hybrid"] = "auto"


class BallConfig(_Section):
    enabled: bool = False


class CourtConfig(_Section):
    width: float = Field(default=10.0, gt=0)
    length: float = Field(default=20.0, gt=0)
    service_line_from_net: float = Field(default=6.95, gt=0)


class Settings(_Section):
    paths: PathsConfig
    processing: ProcessingConfig = ProcessingConfig()
    ball: BallConfig = BallConfig()
    court: CourtConfig = CourtConfig()


def find_repo_root(start: Path) -> Path | None:
    """Return the closest ancestor of ``start`` (inclusive) that is a git checkout."""
    for candidate in (start, *start.parents):
        if (candidate / ".git").exists():
            return candidate
    return None


def default_config_path() -> Path:
    """``$PADEL_CONFIG`` if set, otherwise ``padel.toml`` in the current directory."""
    env = os.environ.get(CONFIG_ENV_VAR)
    return Path(env) if env else Path.cwd() / DEFAULT_CONFIG_NAME


def _is_within(path: Path, parent: Path) -> bool:
    return path == parent or parent in path.parents


def _resolve_paths(paths: PathsConfig, base: Path) -> PathsConfig:
    def resolve(p: Path) -> Path:
        p = p.expanduser()
        return (p if p.is_absolute() else base / p).resolve()

    return PathsConfig(
        videos_dir=resolve(paths.videos_dir),
        work_dir=resolve(paths.work_dir),
        models_dir=resolve(paths.models_dir),
    )


def _format_validation_error(exc: ValidationError) -> str:
    parts = []
    for err in exc.errors():
        loc = ".".join(str(x) for x in err["loc"])
        parts.append(f"{loc}: {err['msg']}")
    return "; ".join(parts)


def parse_settings(data: dict[str, object], *, base_dir: Path, repo_root: Path | None) -> Settings:
    """Validate raw TOML data. Relative paths are resolved against ``base_dir``."""
    try:
        settings = Settings.model_validate(data)
    except ValidationError as exc:
        raise ConfigError(f"padel.toml no es válido: {_format_validation_error(exc)}") from None

    resolved = _resolve_paths(settings.paths, base_dir.resolve())
    if repo_root is not None:
        root = repo_root.resolve()
        inside = [
            key
            for key in ("videos_dir", "work_dir", "models_dir")
            if _is_within(getattr(resolved, key), root)
        ]
        if inside:
            raise ConfigError(
                "Estas carpetas de padel.toml están dentro del repositorio y deben estar "
                f"fuera de él (privacidad): {', '.join('paths.' + k for k in inside)}"
            )
    return settings.model_copy(update={"paths": resolved})


def load_settings(path: Path | None = None, *, repo_root: Path | None = None) -> Settings:
    """Read and validate a ``padel.toml`` file.

    ``repo_root`` defaults to the git checkout that contains the current directory or the
    config file, if any.
    """
    config_path = (path or default_config_path()).expanduser()
    if not config_path.is_file():
        raise ConfigError(
            f"No se encuentra {config_path.name}. Copia padel.toml.example como padel.toml "
            f"o indica otra ruta con --config o la variable {CONFIG_ENV_VAR}."
        )
    try:
        with config_path.open("rb") as fh:
            data = tomllib.load(fh)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{config_path.name} no es TOML válido: {exc}") from None

    if repo_root is None:
        repo_root = find_repo_root(Path.cwd().resolve()) or find_repo_root(
            config_path.resolve().parent
        )
    return parse_settings(data, base_dir=config_path.resolve().parent, repo_root=repo_root)


def missing_dirs(settings: Settings) -> list[PathKey]:
    """Names of the configured folders that do not exist yet."""
    keys: tuple[PathKey, ...] = ("videos_dir", "work_dir", "models_dir")
    return [k for k in keys if not getattr(settings.paths, k).is_dir()]
