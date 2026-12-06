"""Detect and track stages on a tiny synthetic video (no real footage)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np

from padel.court.homography import Homography
from padel.players.detect_stage import (
    DetectSettings,
    chunk_is_current,
    load_samples,
    run_detect,
    sample_step,
)
from padel.players.identity import Frame, PlayerState
from padel.players.identity_eval import score_checks
from padel.players.track_stage import MIN_SEGMENT_S, candidates_for, play_segments, run_track
from padel.vision.detector import Detection
from tests.court_synth import camera_homography

SIZE = (640, 360)
FPS = 10


def make_video(path: Path, seconds: int) -> None:
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter.fourcc(*"mp4v"), FPS, SIZE)
    for n in range(seconds * FPS):
        writer.write(np.full((SIZE[1], SIZE[0], 3), n % 255, dtype=np.uint8))
    writer.release()


def homography() -> Homography:
    return Homography(court_to_image=camera_homography(image_size=SIZE, focal_px=410).tolist())


class FourPeople:
    """Finds the four players at fixed court positions in every frame."""

    def __init__(self, hom: Homography) -> None:
        feet = hom.to_image([(2.5, 4.0), (7.5, 4.0), (2.5, 16.0), (7.5, 16.0)])
        self.dets = [Detection(x1=x - 8, y1=y - 40, x2=x + 8, y2=y, score=0.9) for x, y in feet]
        self.calls = 0

    def detect(self, frame: Any) -> list[Detection]:
        self.calls += 1
        return self.dets


def settings() -> DetectSettings:
    return DetectSettings(
        detector="fake",
        tiled=False,
        player_fps=2,
        chunk_seconds=5,
        source_fps=FPS,
        proxy_digest="x",
    )


def test_sample_step() -> None:
    assert sample_step(60, 5) == 12
    assert sample_step(60, 100) == 1


def test_detect_stage_is_resumable_and_tracks(tmp_path: Path) -> None:
    video = tmp_path / "proxy.mp4"
    make_video(video, 30)
    hom = homography()
    detector = FourPeople(hom)
    cfg = settings()
    computed = run_detect(tmp_path, video, hom, detector, cfg)
    assert computed == 6
    first_calls = detector.calls
    assert first_calls >= 55  # 30 s at 2 samples/s
    assert chunk_is_current(tmp_path, 0, cfg)
    # Second run: nothing to do.
    assert run_detect(tmp_path, video, hom, detector, cfg) == 0
    assert detector.calls == first_calls
    # A different setting invalidates the chunks.
    other = cfg.model_copy(update={"player_fps": 1})
    assert not chunk_is_current(tmp_path, 0, other)

    samples = load_samples(tmp_path)
    assert len(samples) >= 55
    tracks = run_track(tmp_path, hom)
    assert len(tracks.segments) == 1
    assert tracks.segments[0].seen_fraction > 0.95
    assert (tmp_path / "tracks.json").is_file()


def test_candidates_for_projects_feet_to_court() -> None:
    from padel.players.detect_stage import Sample

    hom = homography()
    ((x, y),) = hom.to_image([(5.0, 8.0)])
    cands = candidates_for(Sample(t=0, boxes=[(x - 8, y - 40, x + 8, y, 0.9)]), hom)
    assert abs(cands[0].x - 5.0) < 0.05 and abs(cands[0].y - 8.0) < 0.05


def _frame(t: float, seen: int) -> Frame:
    players = [
        PlayerState(player_id=f"J{i + 1}", state="seen" if i < seen else "predicted")
        for i in range(4)
    ]
    return Frame(t=t, players=players)


def test_play_segments_merge_gaps_and_drop_short_ones() -> None:
    frames = [_frame(t * 0.2, 4) for t in range(300)]  # 60 s of play
    for k in range(100, 110):  # a 2 s gap is bridged
        frames[k] = _frame(frames[k].t, 0)
    short = [_frame(70 + t * 0.2, 4) for t in range(20)]  # 4 s: too short
    segments = play_segments(frames + short)
    assert len(segments) == 1
    assert segments[0].end - segments[0].start > MIN_SEGMENT_S


def test_score_checks(tmp_path: Path) -> None:
    path = tmp_path / "c.csv"
    path.write_text(
        "check,t,J1,J2,J3,J4\n1,10.0,ok,ok,mal,no_visible\n2,20.0,ok,,ok,ok\n", encoding="utf-8"
    )
    assert score_checks(path) == (5, 6)
