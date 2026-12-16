"""Synthetic tests for the classical ball baseline."""

from __future__ import annotations

import cv2
import numpy as np

from padel.ball.classical import (
    Candidate,
    ClassicalBallTracker,
    find_candidates,
    link,
    to_gray,
)


def _frames(positions: list[tuple[float, float] | None], seed: int = 0) -> list[np.ndarray]:
    rng = np.random.default_rng(seed)
    base = np.full((120, 200, 3), 90, np.uint8)
    out = []
    for pos in positions:
        f = base.copy()
        f = np.clip(f.astype(int) + rng.integers(-3, 4, f.shape), 0, 255).astype(np.uint8)
        if pos is not None:
            cv2.circle(f, (round(pos[0]), round(pos[1])), 3, (240, 240, 240), -1)
        out.append(f)
    return out


def test_candidate_found_at_ball_position() -> None:
    frames = _frames([(40, 60), (50, 60), (60, 60)])
    g = [to_gray(f) for f in frames]
    cands = find_candidates(g[0], g[1], g[2])
    assert len(cands) == 1
    assert abs(cands[0].x - 50) < 2 and abs(cands[0].y - 60) < 2


def test_large_moving_blob_is_not_a_candidate() -> None:
    frames = _frames([None, None, None])
    for i, f in enumerate(frames):
        cv2.rectangle(f, (20 + 5 * i, 20), (60 + 5 * i, 100), (255, 255, 255), -1)
    g = [to_gray(f) for f in frames]
    assert find_candidates(g[0], g[1], g[2]) == []


def test_tracker_follows_a_ball_and_bridges_a_gap() -> None:
    positions: list[tuple[float, float] | None] = [(10 + 6 * i, 50 + i) for i in range(25)]
    positions[12] = None  # ball hidden for one frame
    obs = ClassicalBallTracker().track(_frames(positions))
    seen = {o.frame for o in obs if o.seen}
    assert len(seen) >= 18
    mid = next(o for o in obs if o.frame == 12)
    assert not mid.seen
    assert abs(mid.x - 82) < 8


def test_link_ignores_isolated_noise() -> None:
    per_frame = [[Candidate(10.0 + 90 * (i % 2), 10.0, 20.0)] for i in range(20)]
    assert link(per_frame) == []


def test_tracknet_locate_and_tracker_with_stub_session(tmp_path) -> None:  # type: ignore[no-untyped-def]
    import json

    from padel.ball.tracknet import TrackNetBallTracker, locate

    heat = np.zeros((288, 512), np.float32)
    heat[100:108, 200:208] = 0.9
    cx, cy = locate(heat, (2.5, 2.5)) or (0.0, 0.0)
    assert abs(cx - 204 * 2.5) < 3 and abs(cy - 104 * 2.5) < 3
    assert locate(np.zeros((288, 512), np.float32), (1.0, 1.0)) is None

    model = tmp_path / "m.onnx"
    model.write_bytes(b"x")
    model.with_suffix(".json").write_text(
        json.dumps({"seq_len": 4, "bg_mode": "concat", "width": 512, "height": 288}),
        encoding="utf-8",
    )

    class Stub:
        def run(self, _out, feed):  # type: ignore[no-untyped-def]
            x = feed["frames"]
            assert x.shape == (1, 15, 288, 512)  # (4 frames + background) x 3 channels
            heat = np.zeros((1, 4, 288, 512), np.float32)
            heat[0, 1, 50:56, 60:66] = 1.0
            return [heat]

    frames = [np.zeros((720, 1280, 3), np.uint8) for _ in range(6)]
    obs = TrackNetBallTracker(model, session=Stub()).track(frames)
    assert [o.frame for o in obs] == [1, 5]
    assert abs(obs[0].x - 63 * 2.5) < 3


def test_make_tracker_chooses_the_method(tmp_path) -> None:  # type: ignore[no-untyped-def]
    import pytest

    from padel.ball.classical import ClassicalBallTracker
    from padel.ball.stage import BallMethodError, make_tracker

    assert isinstance(make_tracker("clasico", tmp_path), ClassicalBallTracker)
    with pytest.raises(BallMethodError):
        make_tracker("tracknet", tmp_path)  # model file missing
    with pytest.raises(BallMethodError):
        make_tracker("otro", tmp_path)


def test_tracknet_runs_windows_on_several_sessions_in_order(tmp_path) -> None:  # type: ignore[no-untyped-def]
    import json

    import numpy as np

    from padel.ball.tracknet import TrackNetBallTracker

    model = tmp_path / "m.onnx"
    model.with_suffix(".json").write_text(
        json.dumps({"seq_len": 2, "bg_mode": "", "width": 8, "height": 8}), encoding="utf-8"
    )

    class Stub:
        def run(self, _n, feed):  # type: ignore[no-untyped-def]
            blob = feed["frames"]  # 1 x (3*seq) x 8 x 8; encode the first pixel as the ball spot
            heat = np.zeros((1, 2, 8, 8), dtype=np.float32)
            col = round(float(blob[0, 0, 0, 0]) * 255) % 8
            heat[0, :, 2:5, col : col + 1] = 1.0
            return [heat]

    frames = [np.full((8, 8, 3), i, dtype=np.uint8) for i in range(6)]
    one = TrackNetBallTracker(model, sessions=[Stub()]).track(frames)
    two = TrackNetBallTracker(model, sessions=[Stub(), Stub()]).track(frames)
    assert [o.frame for o in two] == [o.frame for o in one] == sorted(o.frame for o in one)
    assert [(o.x, o.y) for o in two] == [(o.x, o.y) for o in one]


def _stub_model(tmp_path):  # type: ignore[no-untyped-def]
    import json

    model = tmp_path / "m.onnx"
    model.with_suffix(".json").write_text(
        json.dumps({"seq_len": 2, "bg_mode": "", "width": 8, "height": 8}), encoding="utf-8"
    )
    return model


def test_stuck_engine_is_dropped_and_the_other_one_finishes(tmp_path) -> None:  # type: ignore[no-untyped-def]
    import threading

    import numpy as np

    from padel.ball.tracknet import TrackNetBallTracker, TrackNetStuckError

    class Good:
        def run(self, _n, feed):  # type: ignore[no-untyped-def]
            heat = np.zeros((1, 2, 8, 8), dtype=np.float32)
            heat[0, :, 2:5, 3:4] = 1.0
            return [heat]

    class Hung:
        def run(self, _n, feed):  # type: ignore[no-untyped-def]
            threading.Event().wait(30)

    frames = [np.zeros((8, 8, 3), dtype=np.uint8) for _ in range(8)]
    tracker = TrackNetBallTracker(_stub_model(tmp_path), sessions=[Hung(), Good()])
    tracker.window_timeout_s = 0.3
    obs = tracker.track(frames)
    assert [o.frame for o in obs] == list(range(8))  # nothing lost, in order

    only_hung = TrackNetBallTracker(_stub_model(tmp_path), sessions=[Hung()])
    only_hung.window_timeout_s = 0.2
    import pytest

    with pytest.raises(TrackNetStuckError):
        only_hung.track(frames)
