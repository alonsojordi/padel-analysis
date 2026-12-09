"""Stage ``detect``: person detections on sampled frames, in resumable chunks.

Each chunk writes ``detections/chunk_NNNN.json`` with the settings it was made with. A chunk is
skipped on a later run only if its file exists and the settings match, so a cut or a laptop
suspension loses at most one chunk.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from padel.core.timing import Timings, maybe
from padel.court.homography import Homography, court_mask
from padel.players.appearance import LOOKS_VERSION, describe
from padel.video.frames import VideoSource
from padel.vision.bench import court_region
from padel.vision.detector import Detection, Image, PlayerDetector, detect_tiled

ProgressFn = Callable[[int, int], None]
Windows = list[tuple[float, float]]
DETECTIONS_DIR = "detections"
MIN_SCORE = 0.3


class DetectSettings(BaseModel):
    """Everything that changes the detections: a different value means redo the chunk."""

    model_config = ConfigDict(frozen=True)

    detector: str  # model name plus input size, e.g. "rfdetr-nano"
    tiled: bool
    player_fps: float
    chunk_seconds: int
    source_fps: int
    proxy_digest: str  # digest of the frames' source: the proxy, or the original since T-81
    windows: str = ""  # digest of the play windows (T-82); empty = whole video

    def digest(self) -> str:
        # ``windows`` only enters when used, so chunks made before T-82 stay valid.
        exclude = None if self.windows else {"windows"}
        return hashlib.sha256(self.model_dump_json(exclude=exclude).encode()).hexdigest()[:16]

    def legacy_digest(self) -> str:
        """Digest of the first version, which also listed the colour descriptor version."""
        data = self.model_dump(exclude={"windows"})
        data["appearance"] = "colour-v1"
        text = json.dumps(data, separators=(",", ":"))
        return hashlib.sha256(text.encode()).hexdigest()[:16]


class Sample(BaseModel):
    model_config = ConfigDict(frozen=True)

    t: float
    boxes: list[tuple[float, float, float, float, float]]  # x1, y1, x2, y2, score
    looks: list[tuple[float, ...] | None] = []  # clothing colour per box (ADR 0006)


class Chunk(BaseModel):
    model_config = ConfigDict(frozen=True)

    settings_digest: str
    looks_version: str = ""
    index: int
    samples: list[Sample]


def chunk_path(match_dir: Path, index: int) -> Path:
    return match_dir / DETECTIONS_DIR / f"chunk_{index:04d}.json"


def chunk_is_current(match_dir: Path, index: int, settings: DetectSettings) -> bool:
    path = chunk_path(match_dir, index)
    if not path.is_file():
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return data.get("settings_digest") in (settings.digest(), settings.legacy_digest())


def sample_step(source_fps: int, player_fps: float) -> int:
    """Frames to advance between samples (at least 1)."""
    return max(round(source_fps / player_fps), 1)


def on_court(detections: list[Detection], mask: Image) -> list[Detection]:
    """Keep detections with enough confidence whose feet are inside the court mask."""
    h, w = mask.shape
    kept = []
    for d in detections:
        if d.score < MIN_SCORE:
            continue
        fx, fy = d.foot
        px, py = round(fx), round(min(fy, h - 1))
        if 0 <= px < w and 0 <= py < h and mask[py, px] != 0:
            kept.append(d)
    return kept


def chunk_windows(
    start: float, end: float, fps: float, windows: Windows | None
) -> list[tuple[float, float]]:
    """Parts of the chunk ``[start, end)`` to sample, aligned to the chunk's sample grid."""
    if windows is None:
        return [(start, end - start)] if end > start else []
    out: list[tuple[float, float]] = []
    for w_start, w_end in windows:
        lo, hi = max(start, w_start), min(end, w_end)
        if hi <= lo:
            continue
        lo = start + math.ceil(round((lo - start) * fps, 6)) / fps  # stay on the grid
        if hi > lo:
            out.append((lo, hi - lo))
    return out


def run_detect(
    match_dir: Path,
    video: VideoSource,
    homography: Homography,
    detector: PlayerDetector,
    settings: DetectSettings,
    progress: ProgressFn | None = None,
    *,
    windows: Windows | None = None,
    timings: Timings | None = None,
) -> int:
    """Detect people on sampled frames; return how many chunks were (re)computed.

    With ``windows`` (T-82) only the frames inside them are analysed; chunks outside are written
    empty so the stage still resumes and later stages see the gaps.
    """
    out_dir = match_dir / DETECTIONS_DIR
    out_dir.mkdir(exist_ok=True)
    width, height = video.size
    mask = court_mask(homography, (width, height))
    cx1, _, cx2, _ = court_region(mask)
    region = (cx1, 0, cx2, height)
    fps = settings.player_fps
    duration = video.duration
    n_chunks = max(math.ceil(duration / settings.chunk_seconds), 1)
    plans = []
    for index in range(n_chunks):
        start = index * settings.chunk_seconds
        end = min(start + settings.chunk_seconds, duration)
        parts = chunk_windows(start, end, fps, windows)
        plans.append((index, parts, sum(math.ceil(length * fps - 1e-6) for _, length in parts)))
    total = max(sum(p[2] for p in plans), 1)
    done = 0
    computed = 0
    for index, parts, expected in plans:
        if chunk_is_current(match_dir, index, settings):
            with maybe(timings, "refresh_looks"):
                refresh_looks(match_dir, index, video)
            done += expected
            if progress:
                progress(done, total)
            continue
        samples: list[Sample] = []
        for part_start, length in parts:
            frames = iter(video.window(part_start, length, fps))
            while True:
                with maybe(timings, "leer_fotograma"):
                    item = next(frames, None)
                if item is None:
                    break
                t, image = item
                if settings.tiled:
                    found = detect_tiled(detector, image, region, timings=timings)
                else:
                    with maybe(timings, "mosaico_1"):
                        found = detector.detect(image)
                with maybe(timings, "filtro_pista"):
                    kept = on_court(found, mask)
                with maybe(timings, "color_ropa"):
                    looks = [describe(image, (d.x1, d.y1, d.x2, d.y2)) for d in kept]
                samples.append(
                    Sample(
                        t=round(t, 4),
                        boxes=[(d.x1, d.y1, d.x2, d.y2, d.score) for d in kept],
                        looks=looks,
                    )
                )
                done += 1
                if progress:
                    progress(min(done, total), total)
        with maybe(timings, "escribir_bloque"):
            chunk = Chunk(
                settings_digest=settings.digest(),
                looks_version=LOOKS_VERSION,
                index=index,
                samples=samples,
            )
            tmp = chunk_path(match_dir, index).with_suffix(".part")
            tmp.write_text(chunk.model_dump_json(), encoding="utf-8")
            tmp.replace(chunk_path(match_dir, index))
        computed += 1
    if progress:
        progress(total, total)
    return computed


def load_samples(match_dir: Path) -> list[Sample]:
    """All samples of all chunks, in time order."""
    samples: list[Sample] = []
    for path in sorted((match_dir / DETECTIONS_DIR).glob("chunk_*.json")):
        samples.extend(Chunk.model_validate_json(path.read_text(encoding="utf-8")).samples)
    return samples


def refresh_looks(match_dir: Path, index: int, video: VideoSource) -> bool:
    """Recompute only the clothing colours of a finished chunk if their version is old.

    Re-reading frames is much cheaper than detecting again, so a better descriptor does not
    cost a new detection run. Returns True if the chunk was rewritten.
    """
    path = chunk_path(match_dir, index)
    chunk = Chunk.model_validate_json(path.read_text(encoding="utf-8"))
    if chunk.looks_version == LOOKS_VERSION:
        return False
    samples: list[Sample] = []
    for sample in chunk.samples:
        looks: list[tuple[float, ...] | None] = []
        if sample.boxes:
            image = video.frame_at(sample.t)
            looks = [
                describe(image, (b[0], b[1], b[2], b[3])) if image is not None else None
                for b in sample.boxes
            ]
        samples.append(Sample(t=sample.t, boxes=sample.boxes, looks=looks))
    new = Chunk(
        settings_digest=chunk.settings_digest,
        looks_version=LOOKS_VERSION,
        index=chunk.index,
        samples=samples,
    )
    tmp = path.with_suffix(".part")
    tmp.write_text(new.model_dump_json(), encoding="utf-8")
    tmp.replace(path)
    return True
