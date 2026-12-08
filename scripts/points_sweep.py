"""Try point-detector settings against the reference points (task 7). Reads saved positions.

Usage: uv run python scripts/points_sweep.py MATCH [MATCH...]
"""

from __future__ import annotations

import itertools
import sys

from padel.config import load_settings
from padel.eval.points_eval import POINTS_TRUTH_FILE, load_truth, score_points
from padel.metrics.positions import load_positions
from padel.points import audio, segment
from padel.points.audio import AUDIO_FILE, read_wav


def main(matches: list[str]) -> None:
    settings = load_settings(None)
    data = {}
    for m in matches:
        d = settings.paths.work_dir / m
        pos = load_positions(d)
        if pos is None:
            continue
        samples, rate = read_wav(d / AUDIO_FILE)
        data[m] = (pos, samples, rate, load_truth(d / POINTS_TRUTH_FILE))
    print("anchura_max_s fuerza_min hueco_s | " + " | ".join(matches) + " | total")
    for width, strength, gap in itertools.product(
        (99.0, 0.2, 0.14, 0.1), (0.0, 8.0, 12.0), (4.0, 5.0, 6.0)
    ):
        audio.MAX_HIT_WIDTH_S, audio.MIN_STRENGTH, segment.MAX_HIT_GAP_S = width, strength, gap
        cells, total = [], 0
        for pos, samples, rate, truth in data.values():
            hits = audio.hit_times(samples, rate)
            found = segment.find_points(pos, hits)
            sc = score_points(found, truth)
            cells.append(f"{sc.matched}/{sc.reference} (det {sc.detected})")
            total += sc.matched
        print(f"{width:5.2f} {strength:5.1f} {gap:4.1f} | " + " | ".join(cells) + f" | {total}")


if __name__ == "__main__":
    main(sys.argv[1:])
