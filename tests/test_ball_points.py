from collections.abc import Callable, Iterator, Sequence
from pathlib import Path

import numpy as np

from padel.ball.classical import BallObservation, Image
from padel.ball.points_stage import (
    BALL_POINTS_FILE,
    load_ball_points,
    plan_pieces,
    track_points,
)


class FakeVideo:
    duration = 100.0

    def __init__(self) -> None:
        self.calls = 0

    def window(self, start: float, length: float, fps: float) -> Iterator[tuple[float, Image]]:
        self.calls += 1
        for i in range(int(length * fps)):
            yield start + i / fps, np.zeros((4, 4, 3), dtype=np.uint8)


class FakeTracker:
    def track(
        self, frames: Sequence[Image], progress: Callable[[int, int], None] | None = None
    ) -> list[BallObservation]:
        if progress:
            progress(len(frames), len(frames))
        return [BallObservation(1, 2.0, 3.0, True), BallObservation(2, 0.0, 0.0, False)]


def test_plan_merges_overlaps_and_cuts_long_stretches() -> None:
    pieces = plan_pieces([(10, 20), (21, 30), (60, 100)], 100.0, margin=2.0)
    assert pieces[0].start == 8.0
    assert all(p.end - p.start <= 15.0 for p in pieces)
    # the first two points merge (gap 1 s < 2 x margin); the last one is clipped to the video
    assert pieces[-1].end == 100.0
    assert plan_pieces([(5, 5)], 100.0) == []


def test_track_saves_resumes_and_only_keeps_seen(tmp_path: Path) -> None:
    video = FakeVideo()
    out = track_points(tmp_path, video, [(10, 20)], FakeTracker(), 10.0, "m")  # type: ignore[arg-type]
    assert out["complete"] is True
    first = out["pieces_done"]["0"]  # type: ignore[index]
    assert first == [{"t": 8.1, "x": 2.0, "y": 3.0}]
    calls = video.calls
    track_points(tmp_path, video, [(10, 20)], FakeTracker(), 10.0, "m")  # type: ignore[arg-type]
    assert video.calls == calls  # nothing recomputed
    track_points(tmp_path, video, [(10, 20)], FakeTracker(), 10.0, "other")  # type: ignore[arg-type]
    assert video.calls > calls  # other model: recomputed
    assert load_ball_points(tmp_path) is not None
    assert (tmp_path / BALL_POINTS_FILE).is_file()
