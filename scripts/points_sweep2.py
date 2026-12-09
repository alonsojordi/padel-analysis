"""Sweep point-detector settings over all reference matches, with leave-one-match-out (task 7).

Usage: uv run python scripts/points_sweep2.py MATCH [MATCH...]
Reads saved positions, audio and points_truth.csv; writes nothing. Precision is only counted for
points inside the stretch the user wrote down (the rest of the match has no reference).
"""

from __future__ import annotations

import itertools
import sys

from padel.config import load_settings
from padel.eval.points_eval import POINTS_TRUTH_FILE, load_truth, score_points
from padel.metrics.positions import load_positions
from padel.points import segment
from padel.points.audio import AUDIO_FILE, hit_times, read_wav

TOL = 2.0
MARGIN_S = 15.0


def main(matches: list[str]) -> None:
    settings = load_settings(None)
    data = {}
    for m in matches:
        d = settings.paths.work_dir / m
        pos = load_positions(d)
        if pos is None:
            continue
        samples, rate = read_wav(d / AUDIO_FILE)
        data[m] = (pos, hit_times(samples, rate), load_truth(d / POINTS_TRUTH_FILE))
    grid = list(
        itertools.product(
            (0.0, 1.0, 2.0, 3.0),  # start pad
            (0.0, 1.0, 2.0, 3.0),  # tail
            (3.0, 4.0, 5.0, 6.0, 8.0),  # hit gap
            (2, 3, 4),  # min hits
        )
    )
    table: dict[tuple[float, float, float, int], dict[str, tuple[int, int, int]]] = {}
    for pad, tail, gap, hits_min in grid:
        segment.START_PAD_S, segment.TAIL_S = pad, tail
        segment.MAX_HIT_GAP_S, segment.MIN_HITS = gap, hits_min
        row = {}
        for m, (pos, hits, truth) in data.items():
            found = segment.find_points(pos, hits)
            lo = min(a for a, _ in truth) - MARGIN_S
            hi = max(b for _, b in truth) + MARGIN_S
            inside = [p for p in found if lo <= p.start and p.end <= hi]
            sc = score_points(inside, truth, TOL)
            row[m] = (sc.matched, sc.reference, sc.detected)
        table[(pad, tail, gap, hits_min)] = row
    base = table[(0.0, 1.0, 4.0, 3)]
    print("base (actual):", {m: f"{a}/{b} det {c}" for m, (a, b, c) in base.items()})
    ranked = sorted(table.items(), key=lambda kv: -sum(v[0] for v in kv[1].values()))
    print("mejores 8 por total:")
    for key, row in ranked[:8]:
        print(
            key,
            {m: f"{a}/{b} det {c}" for m, (a, b, c) in row.items()},
            sum(v[0] for v in row.values()),
        )
    print("dejando un partido fuera (ajuste en los demás, prueba en él):")
    held = 0
    refs = 0
    for m in data:
        best = max(table.items(), key=lambda kv: sum(v[0] for k, v in kv[1].items() if k != m))
        a, b, c = best[1][m]
        bb = base[m]
        held += a
        refs += b
        print(f"  {m}: elige {best[0]} -> {a}/{b} (det {c}); base {bb[0]}/{bb[1]} (det {bb[2]})")
    print(f"total fuera de muestra: {held}/{refs}; base {sum(v[0] for v in base.values())}/{refs}")


if __name__ == "__main__":
    main(sys.argv[1:])
