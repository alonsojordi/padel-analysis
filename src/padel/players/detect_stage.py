"""Stage ``detect``: person detections on sampled frames, in resumable chunks.

Each chunk writes ``detections/chunk_NNNN.json`` with the settings it was made with. A chunk is
skipped on a later run only if its file exists and the settings match, so a cut or a laptop
suspension loses at most one chunk.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from pathlib import Path

import cv2
import numpy as np
from pydantic import BaseModel, ConfigDict

from padel.court.homography import Homography, court_mask
from padel.players.appearance import LOOKS_VERSION, describe
from padel.vision.bench import court_region
from padel.vision.detector import Detection, Image, PlayerDetector, detect_tiled

ProgressFn = Callable[[int, int], None]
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
    proxy_digest: str

    def digest(self) -> str:
        return hashlib.sha256(self.model_dump_json().encode()).hexdigest()[:16]

    def legacy_digest(self) -> str:
        """Digest of the first version, which also listed the colour descriptor version."""
        data = self.model_dump()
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


def run_detect(
    match_dir: Path,
    proxy: Path,
    homography: Homography,
    detector: PlayerDetector,
    settings: DetectSettings,
    progress: ProgressFn | None = None,
) -> int:
    """Detect people on sampled frames; return how many chunks were (re)computed."""
    out_dir = match_dir / DETECTIONS_DIR
    out_dir.mkdir(exist_ok=True)
    cap = cv2.VideoCapture(str(proxy))
    try:
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        mask = court_mask(homography, (width, height))
        cx1, _, cx2, _ = court_region(mask)
        region = (cx1, 0, cx2, height)
        chunk_frames = settings.chunk_seconds * settings.source_fps
        step = sample_step(settings.source_fps, settings.player_fps)
        n_chunks = -(-total_frames // chunk_frames)
        per_chunk = -(-chunk_frames // step)
        done = 0
        computed = 0
        for index in range(n_chunks):
            first = index * chunk_frames
            last = min(first + chunk_frames, total_frames)
            wanted = range(first, last, step)
            if chunk_is_current(match_dir, index, settings):
                refresh_looks(match_dir, index, cap, settings.source_fps)
                done += len(wanted)
                if progress:
                    progress(done, n_chunks * per_chunk)
                continue
            cap.set(cv2.CAP_PROP_POS_FRAMES, first)
            samples: list[Sample] = []
            frame_no = first
            for target in wanted:
                while frame_no < target:
                    if not cap.grab():
                        break
                    frame_no += 1
                ok, frame = cap.read()
                frame_no += 1
                if not ok:
                    break
                image = np.asarray(frame, dtype=np.uint8)
                found = (
                    detect_tiled(detector, image, region)
                    if settings.tiled
                    else detector.detect(image)
                )
                kept = on_court(found, mask)
                samples.append(
                    Sample(
                        t=target / settings.source_fps,
                        boxes=[(d.x1, d.y1, d.x2, d.y2, d.score) for d in kept],
                        looks=[describe(image, (d.x1, d.y1, d.x2, d.y2)) for d in kept],
                    )
                )
                done += 1
                if progress:
                    progress(done, n_chunks * per_chunk)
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
        return computed
    finally:
        cap.release()


def load_samples(match_dir: Path) -> list[Sample]:
    """All samples of all chunks, in time order."""
    samples: list[Sample] = []
    for path in sorted((match_dir / DETECTIONS_DIR).glob("chunk_*.json")):
        samples.extend(Chunk.model_validate_json(path.read_text(encoding="utf-8")).samples)
    return samples


def refresh_looks(match_dir: Path, index: int, cap: cv2.VideoCapture, source_fps: int) -> bool:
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
            cap.set(cv2.CAP_PROP_POS_FRAMES, round(sample.t * source_fps))
            ok, frame = cap.read()
            image = np.asarray(frame, dtype=np.uint8) if ok else None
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
