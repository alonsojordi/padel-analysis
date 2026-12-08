"""Person detectors behind one interface (CLAUDE.md: each model sits behind an interface).

Two ONNX families are supported by our own small wrapper (no third-party inference package):
RF-DETR (Apache-2.0 sizes only) and YOLOX. Pre- and post-processing are plain numpy functions so
they can be tested with synthetic data.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal, Protocol

import cv2
import numpy as np
import numpy.typing as npt
from pydantic import BaseModel, ConfigDict

from padel.core.timing import Timings, maybe

Image = npt.NDArray[np.uint8]
FloatArray = npt.NDArray[np.float32]

PERSON_SCORE_MIN = 0.3
IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)
YOLOX_STRIDES = (8, 16, 32)
COCO91_PERSON = 1  # RF-DETR uses the 91-id COCO numbering
YOLOX_PERSON = 0  # YOLOX uses the 80-class numbering

Kind = Literal["rfdetr", "yolox"]


class Detection(BaseModel):
    """A person box in pixels (``x1, y1, x2, y2``) with its confidence."""

    model_config = ConfigDict(frozen=True)

    x1: float
    y1: float
    x2: float
    y2: float
    score: float

    @property
    def foot(self) -> tuple[float, float]:
        """Bottom-centre of the box: where the player touches the floor."""
        return ((self.x1 + self.x2) / 2, self.y2)


class PlayerDetector(Protocol):
    """Anything that finds people in a BGR frame."""

    def detect(self, frame: Image) -> list[Detection]: ...


def preprocess_rfdetr(frame: Image, size: int) -> FloatArray:
    """BGR frame -> ``1x3xSxS`` float32, RGB, ImageNet-normalised (plain resize, no padding)."""
    resized = cv2.resize(frame, (size, size), interpolation=cv2.INTER_LINEAR)
    rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
    rgb = (rgb - IMAGENET_MEAN) / IMAGENET_STD
    return np.ascontiguousarray(rgb.transpose(2, 0, 1)[None], dtype=np.float32)


def postprocess_rfdetr(
    boxes: FloatArray,
    logits: FloatArray,
    image_size: tuple[int, int],
    min_score: float = PERSON_SCORE_MIN,
) -> list[Detection]:
    """Decode RF-DETR output: ``boxes`` Nx4 normalised cx,cy,w,h and ``logits`` NxC."""
    width, height = image_size
    scores = 1.0 / (1.0 + np.exp(-logits[:, COCO91_PERSON]))
    out: list[Detection] = []
    for box, score in zip(boxes, scores, strict=True):
        if score < min_score:
            continue
        cx, cy, w, h = (float(v) for v in box)
        out.append(
            Detection(
                x1=(cx - w / 2) * width,
                y1=(cy - h / 2) * height,
                x2=(cx + w / 2) * width,
                y2=(cy + h / 2) * height,
                score=float(score),
            )
        )
    return out


def letterbox(frame: Image, size: int) -> tuple[FloatArray, float]:
    """Resize keeping the aspect ratio, pad with 114 to ``size``. Returns (1x3xSxS, ratio)."""
    ratio = min(size / frame.shape[0], size / frame.shape[1])
    new_w, new_h = round(frame.shape[1] * ratio), round(frame.shape[0] * ratio)
    resized = cv2.resize(frame, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
    canvas = np.full((size, size, 3), 114, dtype=np.uint8)
    canvas[:new_h, :new_w] = resized
    chw = canvas.transpose(2, 0, 1)[None].astype(np.float32)  # BGR, 0-255 (YOLOX convention)
    return np.ascontiguousarray(chw), ratio


def yolox_grid(size: int) -> tuple[FloatArray, FloatArray]:
    """Cell offsets and strides for every YOLOX output row."""
    grids: list[FloatArray] = []
    strides: list[FloatArray] = []
    for stride in YOLOX_STRIDES:
        n = size // stride
        xv, yv = np.meshgrid(np.arange(n), np.arange(n))
        grids.append(np.stack((xv, yv), axis=2).reshape(-1, 2).astype(np.float32))
        strides.append(np.full((n * n, 1), stride, dtype=np.float32))
    return np.concatenate(grids), np.concatenate(strides)


def postprocess_yolox(
    raw: FloatArray,
    ratio: float,
    size: int,
    min_score: float = PERSON_SCORE_MIN,
    iou: float = 0.5,
) -> list[Detection]:
    """Decode raw YOLOX output ``NxD`` (x,y,w,h,obj,classes...) and apply NMS for persons."""
    grid, stride = yolox_grid(size)
    xy = (raw[:, 0:2] + grid) * stride
    wh = np.exp(raw[:, 2:4]) * stride
    scores = raw[:, 4] * raw[:, 5 + YOLOX_PERSON]
    keep = scores >= min_score
    if not keep.any():
        return []
    xy, wh, scores = xy[keep], wh[keep], scores[keep]
    boxes = np.concatenate((xy - wh / 2, xy + wh / 2), axis=1) / ratio
    xywh = [[float(b[0]), float(b[1]), float(b[2] - b[0]), float(b[3] - b[1])] for b in boxes]
    picked = cv2.dnn.NMSBoxes(xywh, [float(s) for s in scores], min_score, iou)
    return [
        Detection(
            x1=float(boxes[i][0]),
            y1=float(boxes[i][1]),
            x2=float(boxes[i][2]),
            y2=float(boxes[i][3]),
            score=float(scores[i]),
        )
        for i in np.asarray(picked).reshape(-1)
    ]


class OnnxDetector:
    """ONNX Runtime person detector (CPU)."""

    def __init__(
        self,
        model_path: Path,
        kind: Kind,
        input_size: int,
        threads: int = 0,
        session: Any | None = None,
    ) -> None:
        self.kind = kind
        self.input_size = input_size
        if session is None:
            import onnxruntime as ort  # type: ignore[import-untyped]

            options = ort.SessionOptions()
            options.intra_op_num_threads = threads
            session = ort.InferenceSession(
                str(model_path), options, providers=["CPUExecutionProvider"]
            )
        self._session = session
        self.timings: Timings | None = None  # set by the caller to measure each part (T-80)
        self._input = session.get_inputs()[0].name
        self.output_names = [o.name for o in session.get_outputs()]

    def describe(self) -> str:
        """Input and output names/shapes (used to check the export once)."""
        ins = [(i.name, i.shape) for i in self._session.get_inputs()]
        outs = [(o.name, o.shape) for o in self._session.get_outputs()]
        return f"entradas={ins} salidas={outs}"

    def detect(self, frame: Image) -> list[Detection]:
        height, width = frame.shape[:2]
        t = self.timings
        if self.kind == "rfdetr":
            with maybe(t, "preprocesado"):
                blob = preprocess_rfdetr(frame, self.input_size)
            with maybe(t, "inferencia"):
                outputs = self._session.run(None, {self._input: blob})
            with maybe(t, "postprocesado"):
                boxes, logits = _split_rfdetr(outputs)
                return postprocess_rfdetr(boxes, logits, (width, height))
        with maybe(t, "preprocesado"):
            blob, ratio = letterbox(frame, self.input_size)
        with maybe(t, "inferencia"):
            raw = self._session.run(None, {self._input: blob})[0]
        with maybe(t, "postprocesado"):
            return postprocess_yolox(np.asarray(raw)[0], ratio, self.input_size)


def _split_rfdetr(outputs: Sequence[Any]) -> tuple[FloatArray, FloatArray]:
    """Pick (boxes Nx4, logits NxC) from the two RF-DETR outputs, whatever their order."""
    arrays = [np.asarray(o)[0].astype(np.float32) for o in outputs[:2]]
    arrays.sort(key=lambda a: a.shape[-1])
    return arrays[0], arrays[1]


def detect_tiled(
    detector: PlayerDetector,
    frame: Image,
    region: tuple[int, int, int, int],
    columns: int = 2,
    overlap: float = 0.15,
    iou: float = 0.5,
    timings: Timings | None = None,
) -> list[Detection]:
    """Run the detector on side-by-side tiles of ``region`` (no upscaling) and merge them.

    Each tile is narrower than the frame, so the model's fixed input shrinks the image less
    and distant players keep more pixels. Duplicates in the overlap are removed with NMS.
    """
    x1, y1, x2, y2 = region
    width = x2 - x1
    tile = width / (columns - (columns - 1) * overlap)
    step = tile * (1 - overlap)
    lefts: list[int] = []
    crops: list[Image] = []
    for c in range(columns):
        left = round(x1 + c * step)
        right = min(round(left + tile), x2)
        lefts.append(left)
        crops.append(frame[y1:y2, left:right])
    if isinstance(detector, HybridDetector):
        with maybe(timings, "mosaicos_a_la_vez"):
            per_tile = detector.detect_tiles(crops)
    else:
        per_tile = []
        for c, crop in enumerate(crops):
            with maybe(timings, f"mosaico_{c + 1}"):
                per_tile.append(detector.detect(crop))
    found: list[Detection] = [
        Detection(x1=d.x1 + left, y1=d.y1 + y1, x2=d.x2 + left, y2=d.y2 + y1, score=d.score)
        for left, dets in zip(lefts, per_tile, strict=True)
        for d in dets
    ]
    if len(found) < 2:
        return found
    with maybe(timings, "nms"):
        boxes = [[d.x1, d.y1, d.x2 - d.x1, d.y2 - d.y1] for d in found]
        picked = cv2.dnn.NMSBoxes(boxes, [d.score for d in found], 0.0, iou)
        return [found[i] for i in np.asarray(picked).reshape(-1)]


Backend = Literal["auto", "cpu", "hybrid"]


class OpenVinoDetector:
    """RF-DETR on the integrated Intel graphics with OpenVINO (T-84).

    The ONNX file is read and compiled by OpenVINO's runtime only. Its model-conversion tools,
    the only part that can send usage data, are never imported (ADR 0007).
    """

    def __init__(self, model_path: Path, device: str = "GPU") -> None:
        import openvino as ov  # type: ignore[import-untyped]

        core = ov.Core()
        self._compiled = core.compile_model(core.read_model(str(model_path)), device)
        shape = self._compiled.inputs[0].get_partial_shape()
        self.input_size = int(shape[2].get_length()) if shape[2].is_static else 640
        self.timings: Timings | None = None

    def detect(self, frame: Image) -> list[Detection]:
        height, width = frame.shape[:2]
        t = self.timings
        with maybe(t, "preprocesado"):
            blob = preprocess_rfdetr(frame, self.input_size)
        with maybe(t, "inferencia_grafica"):
            result = self._compiled([blob])
        with maybe(t, "postprocesado"):
            boxes, logits = _split_rfdetr([result[o] for o in self._compiled.outputs])
            return postprocess_rfdetr(boxes, logits, (width, height))


class HybridDetector:
    """First tile on the integrated graphics, the others on the CPU, at the same time (T-84).

    Both run in native code that releases Python's lock, so the two tiles really overlap and a
    sample takes about as long as the slower of the two (measured: 1.9x faster than CPU only).
    """

    def __init__(self, graphics: PlayerDetector, cpu: PlayerDetector) -> None:
        from concurrent.futures import ThreadPoolExecutor

        self.graphics = graphics
        self.cpu = cpu
        self._pool = ThreadPoolExecutor(max_workers=2)
        self._timings: Timings | None = None

    @property
    def timings(self) -> Timings | None:
        return self._timings

    @timings.setter
    def timings(self, value: Timings | None) -> None:
        self._timings = value
        for d in (self.graphics, self.cpu):
            if hasattr(d, "timings"):
                d.timings = value

    def detect(self, frame: Image) -> list[Detection]:
        return self.cpu.detect(frame)

    def detect_tiles(self, crops: Sequence[Image]) -> list[list[Detection]]:
        if not crops:
            return []
        first = self._pool.submit(self.graphics.detect, crops[0])
        rest = [self._pool.submit(self.cpu.detect, c) for c in crops[1:]]
        return [first.result(), *(f.result() for f in rest)]


def graphics_available() -> bool:
    """True if OpenVINO is installed and sees an Intel integrated GPU."""
    try:
        import openvino as ov

        return "GPU" in ov.Core().available_devices
    except Exception:
        return False


def open_detector(
    path: Path, kind: Kind, threads: int = 0, backend: Backend = "cpu"
) -> OnnxDetector | HybridDetector:
    """Open an ONNX model file; the input size is read from the file itself.

    ``auto`` uses the integrated graphics together with the CPU when OpenVINO sees one, and the
    CPU alone otherwise. ``hybrid`` asks for that combination explicitly.
    """
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = threads
    session = ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])
    shape = session.get_inputs()[0].shape
    size = shape[2] if isinstance(shape[2], int) else 640
    cpu = OnnxDetector(path, kind, size, session=session)
    use_graphics = kind == "rfdetr" and (
        backend == "hybrid" or (backend == "auto" and graphics_available())
    )
    if not use_graphics:
        return cpu
    return HybridDetector(OpenVinoDetector(path), cpu)


def backend_name(detector: object) -> str:
    return "grafica+cpu" if isinstance(detector, HybridDetector) else "cpu"
