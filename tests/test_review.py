"""Review of detected points: edits, undo, reference file (synthetic data only)."""

import csv
from pathlib import Path

import pytest

from padel.points import review as rv
from padel.points.segment import Point, save_points

DURATION = 600.0


def _review() -> rv.Review:
    pts = [Point(10, 30, 0.9, 1.0), Point(40, 50, 0.3, 1.0), Point(60, 90, 0.5, 1.0)]
    return rv._from_detected(pts)


def test_starts_as_a_copy_of_the_detected_points(tmp_path: Path) -> None:
    save_points(tmp_path, [Point(1, 5, 0.8, 1.0)])
    review = rv.load_review(tmp_path)
    assert review is not None and len(review.points) == 1
    assert rv.load_review(tmp_path / "nada") is None
    assert not rv.has_review(tmp_path)


def test_update_validates_and_can_be_undone() -> None:
    r = _review()
    rv.update_point(r, 1, {"start": 12.5, "winner": "A", "status": "reviewed"}, DURATION)
    p = r.points[0]
    assert (p.start, p.winner, p.status) == (12.5, "A", "reviewed")
    for bad in (
        {"start": 29.9},
        {"end": -1},
        {"end": 9999},
        {"winner": "Z"},
        {"id": 5},
        {"nope": 1},
    ):
        with pytest.raises(rv.ReviewError):
            rv.update_point(r, 1, bad, DURATION)
    rv.undo(r)
    assert r.points[0].start == 10 and r.points[0].winner is None
    with pytest.raises(rv.ReviewError):
        rv.undo(r)


def test_split_and_join() -> None:
    r = _review()
    rv.split_point(r, 3, 75.0, DURATION)
    assert [(p.start, p.end) for p in rv.live_points(r)][-2:] == [(60, 75.0), (75.0, 90)]
    with pytest.raises(rv.ReviewError):
        rv.split_point(r, 3, 60.2, DURATION)  # too close to the start
    rv.join_with_next(r, 3)
    live = rv.live_points(r)
    assert (live[-1].start, live[-1].end) == (60, 90)
    with pytest.raises(rv.ReviewError):
        rv.join_with_next(r, 3)  # nothing after it


def test_delete_add_and_ids_stay_unique() -> None:
    r = _review()
    rv.delete_point(r, 2)
    assert [p.id for p in rv.live_points(r)] == [1, 3]
    new = rv.add_point(r, 100, 110, DURATION)
    assert new == 4 and rv.live_points(r)[-1].origin == "manual"
    with pytest.raises(rv.ReviewError):
        rv.add_point(r, 100, 100.2, DURATION)
    with pytest.raises(rv.ReviewError):
        rv.delete_point(r, 2)  # already gone
    rv.undo(r)
    assert [p.id for p in rv.live_points(r)] == [1, 3]


def test_next_to_review_orders() -> None:
    r = _review()
    assert rv.next_to_review(r, None, doubtful_first=True) == 2  # lowest confidence
    assert rv.next_to_review(r, 1, doubtful_first=False) == 2  # next in time
    for p in r.points:
        p.status = "reviewed"
    assert rv.next_to_review(r, None, doubtful_first=True) is None


def test_finish_writes_reference_without_touching_old_truth(tmp_path: Path) -> None:
    (tmp_path / "points_truth.csv").write_text("start_s,end_s\n1,2\n", encoding="utf-8")
    r = _review()
    rv.delete_point(r, 2)
    path = rv.finish(tmp_path, r)
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    assert [(row["start_s"], row["end_s"]) for row in rows] == [
        ("10.00", "30.00"),
        ("60.00", "90.00"),
    ]
    assert (tmp_path / "points_truth.csv").read_text(encoding="utf-8") == "start_s,end_s\n1,2\n"
    assert rv.load_review(tmp_path).finished  # type: ignore[union-attr]
    rv.update_point(r, 1, {"winner": "B"}, DURATION)
    assert not r.finished  # editing reopens it


def test_effective_points_prefer_the_review(tmp_path: Path) -> None:
    save_points(tmp_path, [Point(1, 5, 0.8, 1.0), Point(10, 20, 0.8, 1.0)])
    assert len(rv.effective_points(tmp_path) or []) == 2
    review = rv.load_review(tmp_path)
    assert review is not None
    rv.delete_point(review, 1)
    rv.save_review(tmp_path, review)
    assert [(p.start, p.end) for p in rv.effective_points(tmp_path) or []] == [(10, 20)]
    assert rv.effective_points(tmp_path / "nada") is None


def test_stale_report_clips_are_dropped_when_points_change(tmp_path: Path) -> None:
    from padel import pipeline

    clips = tmp_path / "clips"
    clips.mkdir()
    (clips / "punto-01.mp4").write_bytes(b"x")
    # clips made before any review (no mark) are trusted
    pipeline._drop_stale_clips(tmp_path, [Point(1, 5, 0.8, 1.0)])
    assert (clips / "punto-01.mp4").is_file()
    # the points change: numbered clips no longer match
    pipeline._drop_stale_clips(tmp_path, [Point(2, 6, 0.8, 1.0)])
    assert not (clips / "punto-01.mp4").exists()
    # a review exists and the clips have no mark: they are dropped too
    (tmp_path / "clips" / "punto-02.mp4").write_bytes(b"x")
    (clips / pipeline.CLIPS_SIGNATURE).unlink()
    (tmp_path / rv.REVIEW_FILE).write_text("{}", encoding="utf-8")
    pipeline._drop_stale_clips(tmp_path, [Point(2, 6, 0.8, 1.0)])
    assert not (clips / "punto-02.mp4").exists()
