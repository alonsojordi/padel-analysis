"""Detector pre/post-processing, region mapping and bench metrics, all with synthetic data."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from padel.court.homography import Homography, court_mask
from padel.vision.bench import court_region, evaluate, players_on_court
from padel.vision.detector import (
    Detection,
    OnnxDetector,
    detect_in_region,
    letterbox,
    postprocess_rfdetr,
    postprocess_yolox,
    preprocess_rfdetr,
    yolox_grid,
)
from tests.court_synth import camera_homography


def test_preprocess_rfdetr_shape_and_range() -> None:
    frame = np.full((720, 1280, 3), 128, dtype=np.uint8)
    blob = preprocess_rfdetr(frame, 384)
    assert blob.shape == (1, 3, 384, 384)
    assert blob.dtype == np.float32
    assert abs(float(blob[0, 0, 0, 0]) - (128 / 255 - 0.485) / 0.229) < 1e-4


def test_postprocess_rfdetr_keeps_confident_persons() -> None:
    boxes = np.array([[0.5, 0.5, 0.1, 0.2], [0.2, 0.2, 0.1, 0.1]], dtype=np.float32)
    logits = np.full((2, 91), -10.0, dtype=np.float32)
    logits[0, 1] = 5.0  # person
    logits[1, 3] = 5.0  # a car: ignored
    dets = postprocess_rfdetr(boxes, logits, (1000, 500))
    assert len(dets) == 1
    d = dets[0]
    assert (d.x1, d.y1, d.x2, d.y2) == pytest.approx((450, 200, 550, 300))


def test_letterbox_pads_and_returns_ratio() -> None:
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    blob, ratio = letterbox(frame, 640)
    assert blob.shape == (1, 3, 640, 640)
    assert ratio == 0.5
    assert blob[0, 0, 639, 0] == 114


def test_postprocess_yolox_decodes_and_suppresses_duplicates() -> None:
    size = 640
    grid, _stride = yolox_grid(size)
    raw = np.zeros((len(grid), 85), dtype=np.float32)
    raw[:, 2:4] = -5.0  # tiny boxes elsewhere
    # Two overlapping candidates for the same person on stride 8 plus one low-score cell.
    target = 40 * 80 + 50  # row 40, col 50 of the stride-8 grid
    for cell in (target, target + 1):
        raw[cell, 0:2] = 0.5
        raw[cell, 2:4] = np.log(np.array([4.0, 8.0]))  # 32 x 64 px
        raw[cell, 4] = 0.9
        raw[cell, 5] = 0.9
    dets = postprocess_yolox(raw, ratio=0.5, size=size)
    assert len(dets) == 1
    d = dets[0]
    assert d.y2 - d.y1 == pytest.approx(128, abs=1)  # 64 px / ratio


class FakeSession:
    """Mimics the parts of an ONNX Runtime session that OnnxDetector uses."""

    def __init__(self, outputs: list[np.ndarray]) -> None:
        self._outputs = outputs

    def get_inputs(self) -> list[Any]:
        return [type("I", (), {"name": "input", "shape": [1, 3, 384, 384]})()]

    def get_outputs(self) -> list[Any]:
        return [
            type("O", (), {"name": f"o{i}", "shape": list(o.shape)})()
            for i, o in enumerate(self._outputs)
        ]

    def run(self, _names: None, _feed: dict[str, Any]) -> list[np.ndarray]:
        return self._outputs


def test_onnx_detector_rfdetr_output_order_does_not_matter() -> None:
    boxes = np.array([[[0.5, 0.5, 0.2, 0.4]]], dtype=np.float32)
    logits = np.full((1, 1, 91), -10.0, dtype=np.float32)
    logits[0, 0, 1] = 8.0
    frame = np.zeros((100, 200, 3), dtype=np.uint8)
    for outputs in ([boxes, logits], [logits, boxes]):
        det = OnnxDetector(None, "rfdetr", 384, session=FakeSession(outputs))  # type: ignore[arg-type]
        assert len(det.detect(frame)) == 1


class FixedDetector:
    def __init__(self, dets: list[Detection]) -> None:
        self.dets = dets
        self.seen_shape: tuple[int, ...] = ()

    def detect(self, frame: Any) -> list[Detection]:
        self.seen_shape = frame.shape
        return self.dets


def test_detect_in_region_maps_boxes_back() -> None:
    inner = FixedDetector([Detection(x1=20, y1=40, x2=60, y2=100, score=0.9)])
    frame = np.zeros((300, 400, 3), dtype=np.uint8)
    dets = detect_in_region(inner, frame, (100, 50, 300, 250), scale=2.0)
    assert inner.seen_shape[:2] == (400, 400)
    assert (dets[0].x1, dets[0].y1, dets[0].x2, dets[0].y2) == (110, 70, 130, 100)


def _homography() -> Homography:
    return Homography(
        court_to_image=camera_homography(image_size=(1280, 720), focal_px=820).tolist()
    )


def test_players_on_court_counts_halves() -> None:
    hom = _homography()
    mask = court_mask(hom, (1280, 720))
    near = hom.to_image([(3.0, 4.0), (7.0, 4.0)])
    far = hom.to_image([(3.0, 16.0), (7.0, 16.0)])
    dets = [Detection(x1=x - 15, y1=y - 80, x2=x + 15, y2=y, score=0.9) for x, y in [*near, *far]]
    dets.append(Detection(x1=0, y1=0, x2=20, y2=40, score=0.9))  # outside the court
    inside, far_n, near_n = players_on_court(dets, mask, hom)
    assert (len(inside), far_n, near_n) == (4, 2, 2)


def test_evaluate_reports_fractions() -> None:
    hom = _homography()
    mask = court_mask(hom, (1280, 720))
    feet = hom.to_image([(3.0, 4.0), (7.0, 4.0), (3.0, 16.0)])
    dets = [Detection(x1=x - 15, y1=y - 80, x2=x + 15, y2=y, score=0.9) for x, y in feet]
    frames = [np.zeros((720, 1280, 3), dtype=np.uint8)] * 4
    result, _ = evaluate("fake", "completo", FixedDetector(dets), frames, mask, hom)
    assert result.frames == 4
    assert result.frames_with_4 == 0.0
    assert result.frames_far_pair_missing == 1.0
    assert result.frames_near_pair_missing == 0.0
    assert result.mean_players_in_court == 3.0


def test_court_region_is_inside_the_image() -> None:
    mask = np.zeros((100, 200), dtype=np.uint8)
    mask[20:80, 30:170] = 255
    assert court_region(mask, pad=10) == (20, 10, 180, 90)
