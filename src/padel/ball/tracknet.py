"""TrackNetV3 ball tracker running on ONNX Runtime (CPU).

The network (MIT licence, code and checkpoints; see THIRD_PARTY.md) takes a window of
``seq_len`` consecutive frames plus the median background and returns one heatmap per frame.
We export it once to ONNX (``scripts/export_tracknet.py``) so the app needs no PyTorch.
Pre- and post-processing are plain numpy/OpenCV functions so they can be tested synthetically.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import numpy.typing as npt

from padel.ball.classical import BallObservation, Image

FloatArray = npt.NDArray[np.float32]

HEATMAP_THRESHOLD = 0.5
MAX_MEDIAN_FRAMES = 200


def median_background(frames: Sequence[Image], size: tuple[int, int]) -> FloatArray:
    """Median of the (sampled) frames, RGB, resized to ``size`` = (width, height), CHW float."""
    step = max(len(frames) // MAX_MEDIAN_FRAMES, 1)
    median = np.median(np.stack(frames[::step]), axis=0).astype(np.uint8)
    rgb = cv2.cvtColor(median, cv2.COLOR_BGR2RGB)
    resized = cv2.resize(rgb, size, interpolation=cv2.INTER_CUBIC)
    result: FloatArray = np.moveaxis(resized, -1, 0).astype(np.float32)
    return result


def prepare_window(
    window: Sequence[Image], background: FloatArray | None, size: tuple[int, int]
) -> FloatArray:
    """One network input: [background +] frames, RGB, CHW, scaled to 0-1 (shape 1xCxHxW)."""
    chans: list[FloatArray] = [] if background is None else [background]
    for frame in window:
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        resized = cv2.resize(rgb, size, interpolation=cv2.INTER_CUBIC)
        chans.append(np.moveaxis(resized, -1, 0).astype(np.float32))
    stacked = np.concatenate(chans, axis=0) / 255.0
    return np.ascontiguousarray(stacked[None], dtype=np.float32)


def locate(heatmap: FloatArray, scale: tuple[float, float]) -> tuple[float, float] | None:
    """Centre of the largest blob above the threshold, in the original image pixels."""
    mask = (heatmap > HEATMAP_THRESHOLD).astype(np.uint8)
    if not mask.any():
        return None
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    x, y, w, h = max((cv2.boundingRect(c) for c in contours), key=lambda r: r[2] * r[3])
    return (x + w / 2) * scale[0], (y + h / 2) * scale[1]


class TrackNetBallTracker:
    """Ball positions from the exported TrackNetV3 model (one per frame where it fires)."""

    def __init__(self, model: Path, session: Any = None) -> None:
        info = json.loads(model.with_suffix(".json").read_text(encoding="utf-8"))
        self.seq_len = int(info["seq_len"])
        self.bg_mode = str(info["bg_mode"])
        if self.bg_mode not in ("", "concat"):
            raise ValueError(f"Modo de fondo no admitido: {self.bg_mode!r}")
        self.size = (int(info["width"]), int(info["height"]))
        if session is None:
            import onnxruntime as ort  # type: ignore[import-untyped]

            session = ort.InferenceSession(str(model), providers=["CPUExecutionProvider"])
        self.session = session

    def track(
        self, frames: Sequence[Image], progress: Callable[[int, int], None] | None = None
    ) -> list[BallObservation]:
        if not frames:
            return []
        h, w = frames[0].shape[:2]
        scale = (w / self.size[0], h / self.size[1])
        background = median_background(frames, self.size) if self.bg_mode == "concat" else None
        out: list[BallObservation] = []
        for start in range(0, len(frames), self.seq_len):
            window = list(frames[start : start + self.seq_len])
            real = len(window)
            window += [window[-1]] * (self.seq_len - real)  # pad the last window
            heat = self.session.run(
                None, {"frames": prepare_window(window, background, self.size)}
            )[0]
            for k in range(real):
                point = locate(heat[0, k], scale)
                if point is not None:
                    out.append(BallObservation(start + k, point[0], point[1], True))
            if progress is not None:
                progress(min(start + self.seq_len, len(frames)), len(frames))
        return out
