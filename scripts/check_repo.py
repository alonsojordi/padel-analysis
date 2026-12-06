"""Repository safety check (public repository, see CLAUDE.md).

Fails if the files about to be committed (the git index) contain videos, images outside
``docs/``, Parquet or array dumps, model weights, ``padel.toml`` or any file over 5 MB.

Usage::

    uv run python scripts/check_repo.py            # check the git index (pre-commit, CI)
    uv run python scripts/check_repo.py FILE...    # check specific files on disk

Only the standard library is used so it runs before ``uv sync`` if needed.
"""

from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

MAX_BYTES = 5 * 1024 * 1024

VIDEO_EXT = frozenset(
    {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm", ".wmv", ".3gp", ".hevc", ".mts", ".m2ts"}
)
IMAGE_EXT = frozenset(
    {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".heic", ".heif", ".tif", ".tiff"}
)
DATA_EXT = frozenset({".parquet", ".npy", ".npz", ".feather", ".arrow"})
WEIGHT_EXT = frozenset(
    {".onnx", ".pt", ".pth", ".safetensors", ".ckpt", ".pb", ".tflite", ".h5", ".bin", ".engine"}
)
FORBIDDEN_NAMES = frozenset({"padel.toml"})
IMAGES_ALLOWED_UNDER = "docs"


@dataclass(frozen=True)
class Violation:
    path: str
    reason: str


def check_entry(path: str, size: int) -> list[Violation]:
    """Rules for one repository-relative POSIX path with its size in bytes."""
    p = PurePosixPath(path)
    ext = p.suffix.lower()
    found: list[Violation] = []
    if ext in VIDEO_EXT:
        found.append(Violation(path, "vídeo"))
    if ext in IMAGE_EXT and p.parts[0] != IMAGES_ALLOWED_UNDER:
        found.append(Violation(path, "imagen fuera de docs/"))
    if ext in DATA_EXT:
        found.append(Violation(path, "datos (Parquet/NumPy/Arrow)"))
    if ext in WEIGHT_EXT:
        found.append(Violation(path, "peso de modelo"))
    if p.name.lower() in FORBIDDEN_NAMES:
        found.append(Violation(path, "padel.toml (configuración local con rutas)"))
    if size > MAX_BYTES:
        found.append(Violation(path, f"archivo de {size / 1024 / 1024:.1f} MB (> 5 MB)"))
    return found


def _git(args: list[str], cwd: Path) -> bytes:
    return subprocess.run(  # noqa: S603 - fixed git arguments, no shell
        ["git", *args],  # noqa: S607 - git must be on PATH
        cwd=cwd,
        check=True,
        capture_output=True,
    ).stdout


def index_entries(repo: Path) -> list[tuple[str, int]]:
    """``(path, size)`` of every file in the git index (staged content, not the disk)."""
    raw = _git(["ls-files", "--stage", "-z"], repo)
    objects: list[tuple[str, str]] = []
    for record in raw.split(b"\0"):
        if not record:
            continue
        meta, path = record.split(b"\t", 1)
        mode, obj, _stage = meta.split(b" ")
        if mode == b"160000":  # submodule
            continue
        objects.append((path.decode("utf-8"), obj.decode("ascii")))
    if not objects:
        return []
    sizes = subprocess.run(
        ["git", "cat-file", "--batch-check=%(objectsize)"],  # noqa: S607
        cwd=repo,
        input="".join(f"{obj}\n" for _, obj in objects).encode("ascii"),
        check=True,
        capture_output=True,
    ).stdout.split()
    return [(path, int(size)) for (path, _), size in zip(objects, sizes, strict=True)]


def check_entries(entries: list[tuple[str, int]]) -> list[Violation]:
    return [v for path, size in entries for v in check_entry(path, size)]


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args:
        entries = [(Path(a).as_posix(), Path(a).stat().st_size) for a in args]
    else:
        repo = Path(_git(["rev-parse", "--show-toplevel"], Path.cwd()).decode().strip())
        entries = index_entries(repo)

    violations = check_entries(entries)
    if not violations:
        print(f"check_repo: OK ({len(entries)} archivos revisados)")
        return 0
    print("check_repo: el repositorio es público y no puede contener estos archivos:")
    for v in violations:
        print(f"  - {v.path}: {v.reason}")
    print("Quítalos del índice (git rm --cached <archivo>) y revisa .gitignore.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
