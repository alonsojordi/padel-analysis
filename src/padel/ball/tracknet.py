"""TrackNetV3 ball tracker running on ONNX Runtime (CPU).

The network (MIT licence, code and checkpoints; see THIRD_PARTY.md) takes a window of
``seq_len`` consecutive frames plus the median background and returns one heatmap per frame.
We export it once to ONNX (``scripts/export_tracknet.py``) so the app needs no PyTorch.
Pre- and post-processing are plain numpy/OpenCV functions so they can be tested synthetically.
"""

from __future__ import annotations

import json
import queue
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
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


class OpenVinoSession:
    """The exported model on OpenVINO (``CPU`` or integrated ``GPU``), same call as ONNX Runtime.

    Only OpenVINO's runtime is used; its conversion tools (the only part that can send usage
    data) are never imported (ADR 0007).
    """

    def __init__(self, model: Path, device: str) -> None:
        import openvino as ov  # type: ignore[import-untyped]

        core = ov.Core()
        self._compiled = core.compile_model(core.read_model(str(model)), device)
        self.device = device

    def run(self, _names: Any, feed: dict[str, FloatArray]) -> list[FloatArray]:
        result = self._compiled([feed["frames"]])
        return [np.asarray(result[self._compiled.outputs[0]])]


def open_sessions(model: Path, backend: str) -> list[Any]:
    """Sessions that can run windows at the same time: ``cpu`` (ONNX Runtime), ``openvino``
    (OpenVINO on the processor) or ``hybrid`` (integrated graphics + processor, if available)."""
    if backend == "hybrid":
        from padel.vision.detector import graphics_available

        if graphics_available():
            return [OpenVinoSession(model, "GPU"), OpenVinoSession(model, "CPU")]
        backend = "cpu"  # OpenVINO on the processor alone measured slower than ONNX Runtime
    if backend == "openvino":
        return [OpenVinoSession(model, "CPU")]
    import onnxruntime as ort  # type: ignore[import-untyped]

    return [ort.InferenceSession(str(model), providers=["CPUExecutionProvider"])]


class TrackNetBallTracker:
    """Ball positions from the exported TrackNetV3 model (one per frame where it fires)."""

    def __init__(
        self, model: Path, session: Any = None, sessions: Sequence[Any] | None = None
    ) -> None:
        info = json.loads(model.with_suffix(".json").read_text(encoding="utf-8"))
        self.seq_len = int(info["seq_len"])
        self.bg_mode = str(info["bg_mode"])
        if self.bg_mode not in ("", "concat"):
            raise ValueError(f"Modo de fondo no admitido: {self.bg_mode!r}")
        self.size = (int(info["width"]), int(info["height"]))
        if sessions is None:
            sessions = [session] if session is not None else open_sessions(model, "cpu")
        self.sessions = list(sessions)
        self.session = self.sessions[0]

    def track(
        self, frames: Sequence[Image], progress: Callable[[int, int], None] | None = None
    ) -> list[BallObservation]:
        if not frames:
            return []
        h, w = frames[0].shape[:2]
        scale = (w / self.size[0], h / self.size[1])
        background = median_background(frames, self.size) if self.bg_mode == "concat" else None
        starts = list(range(0, len(frames), self.seq_len))
        free: queue.Queue[Any] = queue.Queue()
        for sess in self.sessions:
            free.put(sess)

        def run_window(start: int) -> tuple[int, int, FloatArray]:
            window = list(frames[start : start + self.seq_len])
            real = len(window)
            window += [window[-1]] * (self.seq_len - real)  # pad the last window
            blob = prepare_window(window, background, self.size)
            sess = free.get()
            try:
                heat = sess.run(None, {"frames": blob})[0]
            finally:
                free.put(sess)
            return start, real, heat

        out: list[BallObservation] = []
        with ThreadPoolExecutor(max_workers=len(self.sessions)) as pool:
            # windows go out in order; results come back in order, so the track stays ordered
            for done, (start, real, heat) in enumerate(pool.map(run_window, starts), 1):
                for k in range(real):
                    point = locate(heat[0, k], scale)
                    if point is not None:
                        out.append(BallObservation(start + k, point[0], point[1], True))
                if progress is not None:
                    progress(min(done * self.seq_len, len(frames)), len(frames))
        return out
