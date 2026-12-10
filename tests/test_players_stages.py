"""Detect and track stages on a tiny synthetic video (no real footage)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np

from padel.court.homography import Homography
from padel.players.detect_stage import (
    DETECTIONS_DIR,
    Chunk,
    DetectSettings,
    Sample,
    chunk_is_current,
    load_samples,
    run_detect,
    sample_step,
)
from padel.players.identity import Frame, PlayerState
from padel.players.identity_eval import score_checks
from padel.players.track_stage import (
    MIN_SEGMENT_S,
    candidates_for,
    play_segments,
    run_track,
    static_cells,
)
from padel.video.frames import ProxyVideo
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
    """Finds the four players in every frame; they keep moving, so they are not spectators."""

    def __init__(self, hom: Homography) -> None:
        self.hom = hom
        self.calls = 0

    def detect(self, frame: Any) -> list[Detection]:
        self.calls += 1
        shift = 2.0 * abs(((0.0731 * self.calls) % 2) - 1) - 1.0  # triangle waves: always moving
        lift = abs(((0.0377 * self.calls + 0.3) % 2) - 1) - 0.5
        feet = self.hom.to_image(
            [
                (2.5 + shift, 4.0 + lift),
                (7.5 - shift, 4.0 - lift),
                (2.5 + shift, 16.0 - lift),
                (7.5 - shift, 16.0 + lift),
            ]
        )
        return [Detection(x1=x - 8, y1=y - 40, x2=x + 8, y2=y, score=0.9) for x, y in feet]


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
    source = ProxyVideo(video, "x")
    computed = run_detect(tmp_path, source, hom, detector, cfg)
    assert computed == 6
    first_calls = detector.calls
    assert first_calls >= 55  # 30 s at 2 samples/s
    assert chunk_is_current(tmp_path, 0, cfg)
    # Second run: nothing to do.
    assert run_detect(tmp_path, source, hom, detector, cfg) == 0
    assert detector.calls == first_calls
    # A different setting invalidates the chunks.
    other = cfg.model_copy(update={"player_fps": 1})
    assert not chunk_is_current(tmp_path, 0, other)

    assert len(load_samples(tmp_path)) >= 55


def test_track_stage_ignores_a_fixed_spectator(tmp_path: Path) -> None:
    hom = homography()
    rng = np.random.default_rng(3)
    base = np.array([(2.5, 4.0), (7.5, 4.0), (2.5, 16.0), (7.5, 16.0)])
    pos = base.copy()
    samples = []
    for k in range(240):  # 2 minutes at 2 samples/s
        pos = np.clip(pos + rng.normal(0, 0.6, pos.shape) + 0.04 * (base - pos), 0.5, [9.5, 19.5])
        people = [*pos.tolist(), [10.2, 6.0]]  # the last one sits still behind the fence
        feet = hom.to_image(people)
        boxes = [(x - 8, y - 40, x + 8, y, 0.9) for x, y in feet]
        samples.append(Sample(t=k * 0.5, boxes=boxes))
    out = tmp_path / DETECTIONS_DIR
    out.mkdir()
    chunk = Chunk(settings_digest="x", index=0, samples=samples)
    (out / "chunk_0000.json").write_text(chunk.model_dump_json(), encoding="utf-8")
    cells = static_cells([candidates_for(s, hom) for s in samples])
    assert any(abs(cx - 10.2) < 1.0 for cx, _ in cells)
    tracks = run_track(tmp_path, hom)
    assert len(tracks.segments) == 1
    assert tracks.segments[0].seen_fraction > 0.9
    assert (tmp_path / "tracks.json").is_file()


def test_candidates_for_projects_feet_to_court() -> None:
    hom = homography()
    ((x, y),) = hom.to_image([(5.0, 8.0)])
    cands = candidates_for(Sample(t=0, boxes=[(x - 8, y - 40, x + 8, y, 0.9)]), hom)
    assert abs(cands[0].x - 5.0) < 0.05 and abs(cands[0].y - 8.0) < 0.05


def _frame(t: float, seen: int) -> Frame:
    players = [
        PlayerState(
            player_id=f"J{i + 1}",
            state="seen" if i < seen else "predicted",
            x=5.0,
            y=5.0,
        )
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


def test_legacy_digest_matches_the_first_version() -> None:
    import hashlib

    cfg = settings()
    first = (
        '{"detector":"fake","tiled":false,"player_fps":2.0,"chunk_seconds":5,'
        '"source_fps":10,"proxy_digest":"x","appearance":"colour-v1"}'
    )
    assert cfg.legacy_digest() == hashlib.sha256(first.encode()).hexdigest()[:16]


def test_run_track_uses_colour_models_when_available(tmp_path: Path) -> None:
    """With distinct clothing colours the tracklet path is used and labels follow the colours."""
    from padel.players.appearance import PART_SIZE

    def look(n: int) -> tuple[float, ...]:
        torso = [0.0] * PART_SIZE
        legs = [0.0] * PART_SIZE
        torso[n] = 1.0
        legs[2 * n + 3] = 1.0
        return (*torso, *legs)

    hom = homography()
    rng = np.random.default_rng(4)
    base = np.array([(2.5, 4.0), (7.5, 4.0), (2.5, 16.0), (7.5, 16.0)])
    pos = base.copy()
    samples = []
    for k in range(400):
        pos = np.clip(pos + rng.normal(0, 0.4, pos.shape) + 0.1 * (base - pos), 0.5, [9.5, 19.5])
        feet = hom.to_image(pos.tolist())
        boxes = [(x - 8, y - 40, x + 8, y, 0.9) for x, y in feet]
        samples.append(Sample(t=k * 0.5, boxes=boxes, looks=[look(n) for n in range(4)]))
    out = tmp_path / DETECTIONS_DIR
    out.mkdir()
    chunk = Chunk(settings_digest="x", index=0, samples=samples)
    (out / "chunk_0000.json").write_text(chunk.model_dump_json(), encoding="utf-8")
    tracks = run_track(tmp_path, hom)
    assert tracks.report is not None and tracks.report.models_found
    assert tracks.report.colour_coherence > 0.95
    assert min(tracks.report.seen_fraction.values()) > 0.8


def test_detect_only_inside_windows(tmp_path: Path) -> None:
    video = tmp_path / "proxy.mp4"
    make_video(video, 30)
    hom = homography()
    detector = FourPeople(hom)
    cfg = settings().model_copy(update={"windows": "w1"})
    computed = run_detect(
        tmp_path, ProxyVideo(video, "x"), hom, detector, cfg, windows=[(2.0, 7.0), (21.0, 24.0)]
    )
    assert computed == 6  # every chunk is written, empty ones too
    times = [s.t for s in load_samples(tmp_path)]
    assert times and all(2.0 <= t < 7.0 or 21.0 <= t < 24.0 for t in times)
    assert len(times) == 16  # 5 s + 3 s at 2 samples/s
    assert detector.calls == 16


def test_windows_change_the_digest_but_old_chunks_stay_valid() -> None:
    cfg = settings()
    assert cfg.digest() == cfg.model_copy(update={"windows": ""}).digest()
    assert cfg.digest() != cfg.model_copy(update={"windows": "abc"}).digest()


def test_chunk_windows_stay_on_the_sample_grid() -> None:
    from padel.players.detect_stage import chunk_windows

    assert chunk_windows(0.0, 60.0, 5, None) == [(0.0, 60.0)]
    parts = chunk_windows(60.0, 120.0, 5, [(10.0, 61.03), (100.0, 200.0)])
    assert parts[0][0] == 60.0 and abs(parts[0][1] - 1.03) < 1e-9
    assert parts[1] == (100.0, 20.0)
    assert chunk_windows(0.0, 60.0, 4, [(70.0, 80.0)]) == []


def test_candidates_for_corrects_camera_drift() -> None:
    from padel.court.stabilise import CameraMotion, MotionKey

    hom = homography()
    x, y = hom.to_image([(5.0, 4.0)])[0]
    drift = [[1.0, 0.0, -12.0], [0.0, 1.0, 0.0]]  # picture moved 12 px: bring it back
    moved = Sample(t=3.0, boxes=[(x + 12 - 8, y - 40, x + 12 + 8, y, 0.9)])
    motion = CameraMotion(reference_t=0.0, keys=[MotionKey(t=0.0, matrix=drift, inliers=99)])
    cands = candidates_for(moved, hom, motion)
    assert abs(cands[0].x - 5.0) < 0.05 and abs(cands[0].y - 4.0) < 0.05
