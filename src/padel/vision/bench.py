"""Detector benchmark (T-04): speed and coverage of each model on real frames of a match."""

from __future__ import annotations

import json
import statistics
import time
from collections.abc import Callable
from pathlib import Path

import cv2
import numpy as np
from pydantic import BaseModel, ConfigDict

from padel.court.homography import Homography, court_mask
from padel.vision.detector import (
    Detection,
    Image,
    Kind,
    OnnxDetector,
    PlayerDetector,
    detect_tiled,
)

ProgressFn = Callable[[int, int], None]
BENCH_DIR = "bench"
BENCH_FILE = "bench.json"
NET_Y = 10.0
MIN_SCORE_COUNTED = 0.5
SAMPLE_IMAGES = 12


class BenchModel(BaseModel):
    """A model file in the models folder and how to read its output."""

    model_config = ConfigDict(frozen=True)

    name: str
    kind: Kind
    path: Path


class VariantResult(BaseModel):
    """Numbers for one model with one input variant (whole frame or upscaled court crop)."""

    model_config = ConfigDict(frozen=True)

    model: str
    variant: str
    frames: int
    ms_mean: float
    ms_median: float
    ms_p95: float
    mean_players_in_court: float
    frames_with_4: float  # fraction of frames with exactly four persons on court
    frames_with_at_least_4: float
    frames_far_pair_missing: float  # fraction with fewer than two on the far half
    frames_near_pair_missing: float
    mean_confident_outside_court: float  # persons seen but with feet outside the mask


class BenchReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    match: str
    threads: int
    sampled_frames: int
    results: list[VariantResult]


def sample_frames(video: Path, count: int, progress: ProgressFn | None = None) -> list[Image]:
    """``count`` frames evenly spread over the video (seeking, so no full decode)."""
    cap = cv2.VideoCapture(str(video))
    try:
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if total <= 0:
            raise ValueError("no se pudo leer el vídeo")
        count = min(count, total)
        indices = np.linspace(total * 0.02, total * 0.98, count).astype(int)
        frames: list[Image] = []
        for n, index in enumerate(indices, start=1):
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(index))
            ok, frame = cap.read()
            if ok:
                frames.append(np.asarray(frame, dtype=np.uint8))
            if progress:
                progress(n, count)
        return frames
    finally:
        cap.release()


def court_region(mask: Image, pad: int = 10) -> tuple[int, int, int, int]:
    """Bounding box ``(x1, y1, x2, y2)`` of the court mask, slightly grown."""
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        return 0, 0, mask.shape[1], mask.shape[0]
    h, w = mask.shape
    return (
        max(int(xs.min()) - pad, 0),
        max(int(ys.min()) - pad, 0),
        min(int(xs.max()) + 1 + pad, w),
        min(int(ys.max()) + 1 + pad, h),
    )


def players_on_court(
    detections: list[Detection], mask: Image, homography: Homography
) -> tuple[list[Detection], int, int]:
    """Detections whose feet are inside the court mask, plus counts on far and near halves."""
    h, w = mask.shape
    inside: list[Detection] = []
    far = near = 0
    for d in detections:
        if d.score < MIN_SCORE_COUNTED:
            continue
        fx, fy = d.foot
        px, py = round(fx), round(min(fy, h - 1))
        if not (0 <= px < w and 0 <= py < h) or mask[py, px] == 0:
            continue
        inside.append(d)
        _, cy = homography.to_court([(fx, fy)])[0]
        if cy > NET_Y:
            far += 1
        else:
            near += 1
    return inside, far, near


def _percentile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(int(len(ordered) * q), len(ordered) - 1)]


def evaluate(
    name: str,
    variant: str,
    detector: PlayerDetector,
    frames: list[Image],
    mask: Image,
    homography: Homography,
    tiled: bool = False,
    progress: ProgressFn | None = None,
) -> tuple[VariantResult, list[list[Detection]]]:
    """Run ``detector`` on every frame, timing each call."""
    # Tiles span the full height: players stand on the court but their bodies reach above it.
    cx1, _, cx2, _ = court_region(mask)
    region = (cx1, 0, cx2, mask.shape[0])
    times: list[float] = []
    counts: list[int] = []
    far_missing = near_missing = 0
    outside = 0
    all_dets: list[list[Detection]] = []
    for n, frame in enumerate(frames, start=1):
        start = time.perf_counter()
        dets = detect_tiled(detector, frame, region) if tiled else detector.detect(frame)
        times.append((time.perf_counter() - start) * 1000)
        inside, far, near = players_on_court(dets, mask, homography)
        counts.append(len(inside))
        outside += sum(d.score >= MIN_SCORE_COUNTED for d in dets) - len(inside)
        far_missing += far < 2
        near_missing += near < 2
        all_dets.append(dets)
        if progress:
            progress(n, len(frames))
    total = len(frames)
    result = VariantResult(
        model=name,
        variant=variant,
        frames=total,
        ms_mean=statistics.fmean(times),
        ms_median=statistics.median(times),
        ms_p95=_percentile(times, 0.95),
        mean_players_in_court=statistics.fmean(counts),
        frames_with_4=sum(c == 4 for c in counts) / total,
        frames_with_at_least_4=sum(c >= 4 for c in counts) / total,
        frames_far_pair_missing=far_missing / total,
        frames_near_pair_missing=near_missing / total,
        mean_confident_outside_court=outside / total,
    )
    return result, all_dets


def draw_detections(frame: Image, detections: list[Detection], mask: Image) -> Image:
    """Copy of ``frame`` with the court outline and one box per confident person."""
    out = frame.copy()
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(out, contours, -1, (0, 200, 255), 1)
    for d in detections:
        if d.score < MIN_SCORE_COUNTED:
            continue
        p1, p2 = (round(d.x1), round(d.y1)), (round(d.x2), round(d.y2))
        fx, fy = d.foot
        px, py = round(fx), round(min(fy, out.shape[0] - 1))
        in_court = 0 <= px < out.shape[1] and mask[py, px] != 0
        color = (0, 255, 0) if in_court else (0, 0, 255)  # green: counted, red: outside
        cv2.rectangle(out, p1, p2, color, 2)
        cv2.putText(
            out,
            f"{d.score:.2f}",
            (p1[0], max(p1[1] - 4, 10)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (0, 255, 0),
            1,
        )
    return out


def make_detector(model: BenchModel, threads: int) -> OnnxDetector:
    """Open a model file; the input size is read from the ONNX file itself."""
    import onnxruntime as ort  # type: ignore[import-untyped]

    options = ort.SessionOptions()
    options.intra_op_num_threads = threads
    session = ort.InferenceSession(str(model.path), options, providers=["CPUExecutionProvider"])
    shape = session.get_inputs()[0].shape
    size = shape[2] if isinstance(shape[2], int) else 640
    return OnnxDetector(model.path, model.kind, size, session=session)


def run_bench(
    match_dir: Path,
    proxy: Path,
    homography: Homography,
    models: list[BenchModel],
    frame_count: int = 200,
    threads: int = 0,
    variants: tuple[str, ...] = ("completo", "mosaicos"),
    progress: ProgressFn | None = None,
) -> BenchReport:
    """Benchmark every model; write ``bench/bench.json`` and a few annotated frames."""
    frames = sample_frames(proxy, frame_count)
    height, width = frames[0].shape[:2]
    mask = court_mask(homography, (width, height))
    out_dir = match_dir / BENCH_DIR
    out_dir.mkdir(exist_ok=True)
    steps = len(models) * len(variants) * len(frames)
    done = 0

    def tick(_n: int, _t: int) -> None:
        nonlocal done
        done += 1
        if progress:
            progress(done, steps)

    results: list[VariantResult] = []
    for model in models:
        detector = make_detector(model, threads)
        (out_dir / f"{model.name}.io.txt").write_text(detector.describe(), encoding="utf-8")
        for variant in variants:
            result, dets = evaluate(
                model.name,
                variant,
                detector,
                frames,
                mask,
                homography,
                tiled=variant == "mosaicos",
                progress=tick,
            )
            results.append(result)
            step = max(len(frames) // SAMPLE_IMAGES, 1)
            for i in list(range(0, len(frames), step))[:SAMPLE_IMAGES]:
                image = draw_detections(frames[i], dets[i], mask)
                cv2.imwrite(str(out_dir / f"{model.name}_{variant}_{i:03d}.jpg"), image)
    report = BenchReport(
        match=match_dir.name, threads=threads, sampled_frames=len(frames), results=results
    )
    (out_dir / BENCH_FILE).write_text(report.model_dump_json(indent=2), encoding="utf-8")
    return report


def load_report(match_dir: Path) -> BenchReport | None:
    path = match_dir / BENCH_DIR / BENCH_FILE
    if not path.is_file():
        return None
    return BenchReport.model_validate(json.loads(path.read_text(encoding="utf-8")))
