"""How many reference points are found at several tolerances and by overlap (task 7).

Usage: uv run python scripts/points_tolerance.py MATCH [MATCH...]
Compares the current settings with START_PAD_S=2, TAIL_S=0, hit gap 5 s. Reads saved data only.
"""

from __future__ import annotations

import sys

from padel.config import load_settings
from padel.eval.points_eval import POINTS_TRUTH_FILE, load_truth, score_points
from padel.metrics.positions import load_positions
from padel.points import segment
from padel.points.audio import AUDIO_FILE, hit_times, read_wav

MARGIN_S = 15.0


def overlap(a: tuple[float, float], b: tuple[float, float]) -> float:
    inter = max(0.0, min(a[1], b[1]) - max(a[0], b[0]))
    union = max(a[1], b[1]) - min(a[0], b[0])
    return inter / union if union > 0 else 0.0


def main(matches: list[str]) -> None:
    settings = load_settings(None)
    configs = {"actual": (0.0, 1.0, 4.0, 3), "pad2/cola0/hueco5": (2.0, 0.0, 5.0, 3)}
    for name, (pad, tail, gap, hits_min) in configs.items():
        segment.START_PAD_S, segment.TAIL_S = pad, tail
        segment.MAX_HIT_GAP_S, segment.MIN_HITS = gap, hits_min
        print(f"== {name}")
        totals = {"2s": 0, "3s": 0, "4s": 0, "IoU>=0.5": 0, "IoU>=0.7": 0, "ref": 0}
        for m in matches:
            d = settings.paths.work_dir / m
            pos = load_positions(d)
            if pos is None:
                continue
            samples, rate = read_wav(d / AUDIO_FILE)
            truth = load_truth(d / POINTS_TRUTH_FILE)
            found = segment.find_points(pos, hit_times(samples, rate))
            lo = min(a for a, _ in truth) - MARGIN_S
            hi = max(b for _, b in truth) + MARGIN_S
            inside = [p for p in found if lo <= p.start and p.end <= hi]
            row = {f"{t:g}s": score_points(inside, truth, t).matched for t in (2.0, 3.0, 4.0)}
            best = [max((overlap(t, (p.start, p.end)) for p in inside), default=0.0) for t in truth]
            row["IoU>=0.5"] = sum(b >= 0.5 for b in best)
            row["IoU>=0.7"] = sum(b >= 0.7 for b in best)
            print(f"  {m}: {row} de {len(truth)} (detectados {len(inside)})")
            for k, v in row.items():
                totals[k] += v
            totals["ref"] += len(truth)
        print("  total:", totals)


if __name__ == "__main__":
    main(sys.argv[1:])
