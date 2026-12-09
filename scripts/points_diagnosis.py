"""Diagnose the point detector against the reference points of a match (task 7).

For every reference point: the hits heard around it, when the first and last hit fall relative to
the reference start/end, the longest silence inside it, and which detected point overlaps it.

Usage: uv run python scripts/points_diagnosis.py MATCH
"""

from __future__ import annotations

import sys

import numpy as np

from padel.config import load_settings
from padel.eval.points_eval import POINTS_TRUTH_FILE, load_truth
from padel.points.audio import AUDIO_FILE, load_hits
from padel.points.segment import MAX_HIT_GAP_S, load_points


def main(match: str) -> None:
    settings = load_settings(None)
    match_dir = settings.paths.work_dir / match
    truth = load_truth(match_dir / POINTS_TRUTH_FILE)
    hits = load_hits(match_dir / AUDIO_FILE)
    found = load_points(match_dir) or []
    print(f"{match}: {len(hits)} golpes oídos, {len(found)} puntos detectados")
    for k, (a, b) in enumerate(truth, 1):
        inside = hits[(hits >= a - 4) & (hits <= b + 4)]
        core = hits[(hits >= a) & (hits <= b)]
        gaps = np.diff(core) if len(core) > 1 else np.zeros(0)
        first = f"{core[0] - a:+.1f}" if len(core) else "—"
        last = f"{core[-1] - b:+.1f}" if len(core) else "—"
        before = hits[(hits >= a - 6) & (hits < a)]
        after = hits[(hits > b) & (hits <= b + 6)]
        over = [p for p in found if p.start < b and p.end > a]
        det = "; ".join(f"{p.start:.1f}-{p.end:.1f}" for p in over) or "ninguno"
        print(
            f"punto {k} ({a:.1f}-{b:.1f}, {b - a:.0f} s): golpes dentro {len(core)}, "
            f"1º golpe {first} s del inicio, último {last} s del final, "
            f"mayor silencio {gaps.max() if len(gaps) else 0:.1f} s (límite {MAX_HIT_GAP_S} s), "
            f"golpes sueltos 6 s antes {len(before)} / después {len(after)}; detectado: {det}; "
            f"total en ventana ±4 s: {len(inside)}"
        )
    covered = np.zeros(len(hits), dtype=bool)
    for a, b in truth:
        covered |= (hits >= a - 2) & (hits <= b + 2)
    span = (hits >= min(a for a, _ in truth) - 2) & (hits <= max(b for _, b in truth) + 2)
    stray = hits[span & ~covered]
    print(f"golpes fuera de los puntos de referencia dentro del tramo revisado: {len(stray)}")
    print("  " + ", ".join(f"{t:.1f}" for t in stray[:60]))


if __name__ == "__main__":
    main(sys.argv[1])
