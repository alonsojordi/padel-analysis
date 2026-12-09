"""Ball labels: clip choice, storage and interpolation (the window itself is not tested)."""

from __future__ import annotations

from pathlib import Path

from padel.ball.labeling import (
    CLIP_SECONDS,
    LABEL_FPS,
    Label,
    choose_clips,
    clip_done,
    interpolate,
    load_labels,
    save_labels,
    tile_spans,
)


def test_choose_clips_spreads_over_the_match() -> None:
    starts = [float(s) for s in range(0, 1000, 10)]
    chosen = choose_clips(starts, 10)
    assert len(chosen) == 10 and chosen == sorted(chosen)
    assert chosen[0] < 100 and chosen[-1] > 900
    assert choose_clips([5.0, 9.0], 10) == [5.0, 9.0]


def test_labels_roundtrip_and_resume(tmp_path: Path) -> None:
    path = tmp_path / "ball_labels.csv"
    assert load_labels(path) == []
    labels = [Label(1.0 + k / LABEL_FPS, 0.5, 0.25, k % 5 != 0) for k in range(45)]
    save_labels(path, labels)
    back = load_labels(path)
    assert len(back) == 45 and back[1].visible and not back[0].visible
    assert abs(back[1].x - 0.5) < 1e-4
    assert clip_done(back, 1.0) and not clip_done(back, 50.0)
    assert not clip_done(back[:10], 1.0)
    assert CLIP_SECONDS > 0


def test_interpolate_fills_only_close_visible_marks() -> None:
    marks = [
        Label(0.0, 0.0, 0.0, True),
        Label(0.1, 0.1, 0.2, True),  # close: filled
        Label(1.0, 0.5, 0.5, True),  # far: left alone
        Label(1.1, 0.6, 0.5, False),  # not visible: no fill
    ]
    out = interpolate(marks, step=1 / 60)
    times = [lab.t for lab in out]
    assert len(out) > len(marks)
    assert all(0.0 <= t <= 0.1 or t >= 1.0 for t in times)
    mid = min(out, key=lambda lab: abs(lab.t - 0.05))
    assert abs(mid.x - 0.05) < 0.02 and abs(mid.y - 0.1) < 0.02


def test_tile_spans_cover_each_rally_with_consecutive_clips() -> None:
    assert tile_spans([(10.0, 20.0)]) == [10.0, 13.0, 16.0]
    assert len(tile_spans([(0.0, 20.0), (50.0, 53.0)])) >= 7
