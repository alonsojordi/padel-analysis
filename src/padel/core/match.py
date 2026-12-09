"""Match folders: one per ingested video, inside ``work_dir``."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from padel.video.probe import VideoMeta, probe
from padel.video.proxy import PROXY_NAME, ProxySettings, make_proxy, output_fps

MATCH_FILE = "match.json"
VIDEO_SUFFIXES = frozenset({".mov", ".mp4", ".m4v", ".mkv", ".avi"})


class ProxyInfo(BaseModel):
    model_config = ConfigDict(frozen=True)

    file: str
    fps: int
    width: int
    height: int
    digest: str


class MatchInfo(BaseModel):
    """Contents of ``match.json``. The original video is referenced, never copied."""

    model_config = ConfigDict(frozen=True)

    name: str
    source_file: str
    source_size: int
    source: VideoMeta
    proxy: ProxyInfo | None = None  # optional since T-81: analysis reads the original
    source_path: str | None = None  # where the original was imported from (local only)
    ingested_at: datetime


def default_name(meta: VideoMeta, source: Path) -> str:
    """Recording date and local time, e.g. ``2026-12-06_1140`` (sorts chronologically)."""
    created = meta.created_at or datetime.fromtimestamp(source.stat().st_mtime, tz=UTC)
    return created.astimezone().strftime("%Y-%m-%d_%H%M")


def load_match(match_dir: Path) -> MatchInfo | None:
    path = match_dir / MATCH_FILE
    if not path.is_file():
        return None
    return MatchInfo.model_validate(json.loads(path.read_text(encoding="utf-8")))


def _same_source(info: MatchInfo, source: Path) -> bool:
    return info.source_file == source.name and info.source_size == source.stat().st_size


def find_match_for(work_dir: Path, source: Path) -> MatchInfo | None:
    """Existing match folder created from this video (same file name and size), if any."""
    if not work_dir.is_dir():
        return None
    for match_json in sorted(work_dir.glob(f"*/{MATCH_FILE}")):
        info = load_match(match_json.parent)
        if info and _same_source(info, source):
            return info
    return None


def _free_name(work_dir: Path, base: str) -> str:
    name, n = base, 2
    while (work_dir / name).exists():
        name, n = f"{base}-{n}", n + 1
    return name


def ingest(
    source: Path,
    work_dir: Path,
    *,
    name: str | None = None,
    settings: ProxySettings | None = None,
    progress: Callable[[int, int], None] | None = None,
    make_copy: bool = False,
) -> tuple[MatchInfo, bool]:
    """Probe ``source`` and register it. Returns ``(info, created)``.

    Since T-81 the analysis reads the original video, so no copy is made unless ``make_copy``
    (the lightweight proxy, still used by the ball experiment). Resumable: nothing is redone if
    the match already exists with what was asked.
    """
    settings = settings or ProxySettings()
    meta = probe(source)
    existing = find_match_for(work_dir, source)
    if existing is not None:
        match_dir = work_dir / existing.name
        proxy_ok = existing.proxy is not None and (
            existing.proxy.digest == settings.digest(meta)
            and (match_dir / existing.proxy.file).is_file()
        )
        if (proxy_ok or not make_copy) and existing.source_path == str(source.resolve()):
            return existing, False
        match_name = existing.name
    else:
        match_name = name or _free_name(work_dir, default_name(meta, source))

    match_dir = work_dir / match_name
    match_dir.mkdir(parents=True, exist_ok=True)
    proxy = existing.proxy if existing is not None else None
    if make_copy:
        proxy_path = make_proxy(source, match_dir, meta, settings, progress)
        proxy_meta = probe(proxy_path)
        proxy = ProxyInfo(
            file=PROXY_NAME,
            fps=output_fps(meta),
            width=proxy_meta.width,
            height=proxy_meta.height,
            digest=settings.digest(meta),
        )
    elif progress:
        progress(1, 1)
    info = MatchInfo(
        name=match_name,
        source_file=source.name,
        source_size=source.stat().st_size,
        source=meta,
        proxy=proxy,
        source_path=str(source.resolve()),
        ingested_at=datetime.now(tz=UTC),
    )
    tmp = match_dir / f"{MATCH_FILE}.tmp"
    tmp.write_text(info.model_dump_json(indent=2), encoding="utf-8")
    tmp.replace(match_dir / MATCH_FILE)
    return info, True


def source_video(info: MatchInfo, videos_dir: Path) -> Path | None:
    """The original recording of a match, if it is still where it was imported from."""
    candidates = [Path(info.source_path)] if info.source_path else []
    candidates.append(videos_dir / info.source_file)
    for path in candidates:
        if path.is_file() and path.stat().st_size == info.source_size:
            return path
    return None


def list_videos(videos_dir: Path) -> list[Path]:
    return sorted(
        p for p in videos_dir.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_SUFFIXES
    )
