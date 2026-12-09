"""Regression bench: identity scoring that ignores label names, and the blocking rules."""

from __future__ import annotations

from padel.eval.regression import (
    Snapshot,
    TruthRow,
    compare,
    load_baseline,
    save_baseline,
    score_identity,
)
from padel.players.identity import Frame, PlayerState


def frame(t: float, labels: dict[str, tuple[float, float]]) -> Frame:
    return Frame(
        t=t,
        players=[PlayerState(player_id=k, state="seen", x=v[0], y=v[1]) for k, v in labels.items()],
    )


def test_identity_score_ignores_label_names() -> None:
    # tracker calls blanca "J3" and negra "J1" everywhere: still 100 %
    frames = [frame(0.0, {"J3": (2, 3), "J1": (7, 3)}), frame(5.0, {"J3": (3, 4), "J1": (6, 5)})]
    truth = [
        TruthRow(0.0, 2, 3, "blanca"),
        TruthRow(0.0, 7, 3, "negra"),
        TruthRow(5.0, 3, 4, "blanca"),
        TruthRow(5.0, 6, 5, "negra"),
    ]
    assert score_identity(frames, truth) == (4, 4)


def test_identity_score_counts_swaps_and_misses_as_wrong() -> None:
    frames = [frame(0.0, {"J1": (2, 3), "J2": (7, 3)}), frame(5.0, {"J2": (3, 4), "J1": (6, 5)})]
    truth = [
        TruthRow(0.0, 2, 3, "a"),
        TruthRow(0.0, 7, 3, "b"),
        TruthRow(5.0, 3, 4, "a"),  # swapped: a is now J2
        TruthRow(5.0, 6, 5, "b"),
        TruthRow(5.0, 9, 9, "a"),  # sample there but nobody near: a miss
    ]
    correct, total = score_identity(frames, truth)
    assert total == 5 and correct == 2


def test_identity_score_leaves_out_moments_not_analysed() -> None:
    # 9.0 s has no sample (warm-up or a pause skipped on purpose): neither right nor wrong
    frames = [frame(0.0, {"J1": (2, 3), "J2": (7, 3)})]
    truth = [TruthRow(0.0, 2, 3, "a"), TruthRow(0.0, 7, 3, "b"), TruthRow(9.0, 1, 1, "a")]
    assert score_identity(frames, truth) == (2, 2)


def test_compare_blocks_real_drops_only() -> None:
    old = Snapshot(90, 100, 6, 10, 9, [800.0, 700.0])
    assert compare(old, Snapshot(89, 100, 6, 10, 9, [800.0, 700.0])) == ([], [])  # -1 point
    problems, _ = compare(old, Snapshot(80, 100, 6, 10, 9, [800.0, 700.0]))
    assert len(problems) == 1 and "identidades" in problems[0]
    problems, _ = compare(old, Snapshot(90, 100, 4, 10, 9, [800.0, 700.0]))
    assert len(problems) == 1 and "puntos" in problems[0]
    _, warnings = compare(old, Snapshot(90, 100, 6, 10, 9, [900.0, 700.0]))
    assert len(warnings) == 1


def test_baseline_roundtrip(tmp_path) -> None:  # type: ignore[no-untyped-def]
    snap = {"m": Snapshot(3, 4, 1, 2, 2, [1.0])}
    save_baseline(tmp_path / "b.json", snap)
    assert load_baseline(tmp_path / "b.json") == snap
    assert load_baseline(tmp_path / "none.json") == {}
