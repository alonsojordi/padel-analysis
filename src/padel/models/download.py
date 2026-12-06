"""Explicit, verified download of model weights.

This is the only place where the application uses the network (see CLAUDE.md). Files are
streamed to a temporary ``.part`` file and only moved into place if the SHA-256 matches.
"""

from __future__ import annotations

import hashlib
import urllib.request
from collections.abc import Callable
from contextlib import AbstractContextManager
from pathlib import Path
from typing import BinaryIO

from padel.models.registry import ModelSpec

CHUNK_BYTES = 1024 * 1024
DEFAULT_TIMEOUT_S = 60.0

Opener = Callable[[str, float], AbstractContextManager[BinaryIO]]


class DownloadError(Exception):
    """Download or verification failed. The message contains no local paths."""


def _urlopen(url: str, timeout: float) -> AbstractContextManager[BinaryIO]:
    if not url.startswith("https://"):
        raise DownloadError("Solo se permiten descargas por https.")
    request = urllib.request.Request(url, headers={"User-Agent": "padel-models"})  # noqa: S310
    response: AbstractContextManager[BinaryIO] = urllib.request.urlopen(  # noqa: S310
        request, timeout=timeout
    )
    return response


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest()


def model_path(spec: ModelSpec, models_dir: Path) -> Path:
    return models_dir / spec.name / spec.version / spec.filename


def is_installed(spec: ModelSpec, models_dir: Path) -> bool:
    """True if the file exists and its SHA-256 matches the registry."""
    path = model_path(spec, models_dir)
    return path.is_file() and sha256_file(path) == spec.sha256


def download(
    spec: ModelSpec,
    models_dir: Path,
    *,
    opener: Opener = _urlopen,
    timeout: float = DEFAULT_TIMEOUT_S,
    force: bool = False,
) -> Path:
    """Download ``spec`` into ``models_dir`` and verify it. Returns the final path."""
    target = model_path(spec, models_dir)
    if not force and is_installed(spec, models_dir):
        return target

    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".part")
    digest = hashlib.sha256()
    try:
        with opener(spec.url, timeout) as response, partial.open("wb") as out:
            while chunk := response.read(CHUNK_BYTES):
                digest.update(chunk)
                out.write(chunk)
    except DownloadError:
        partial.unlink(missing_ok=True)
        raise
    except OSError as exc:
        partial.unlink(missing_ok=True)
        raise DownloadError(f"No se pudo descargar {spec.name}: {type(exc).__name__}") from None

    if digest.hexdigest() != spec.sha256:
        partial.unlink(missing_ok=True)
        raise DownloadError(
            f"El SHA-256 de {spec.name} no coincide con el registro. El archivo se ha descartado."
        )
    partial.replace(target)
    return target
