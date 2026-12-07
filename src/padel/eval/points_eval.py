"""Compare detected points with a hand-made list (T-41).

The reference file is a CSV with ``start_s,end_s`` (seconds from the start of the video) and lives
in the match folder, never in the repository. A detected point is correct when its start and its end
are both within ``TOLERANCE_S`` of a different reference point.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

from padel.points.segment import Point

POINTS_TRUTH_FILE = "points_truth.csv"
TOLERANCE_S = 2.0


@dataclass(frozen=True)
class PointsScore:
    reference: int
    detected: int
    matched: int

    @property
    def recall(self) -> float:
        return self.matched / self.reference if self.reference else 0.0

    @property
    def precision(self) -> float:
        return self.matched / self.detected if self.detected else 0.0


def load_truth(path: Path) -> list[tuple[float, float]]:
    with path.open(encoding="utf-8", newline="") as fh:
        return [(float(r["start_s"]), float(r["end_s"])) for r in csv.DictReader(fh)]


def score_points(
    found: list[Point], truth: list[tuple[float, float]], tolerance: float = TOLERANCE_S
) -> PointsScore:
    used: set[int] = set()
    matched = 0
    for a, b in truth:
        for k, p in enumerate(found):
            if k not in used and abs(p.start - a) <= tolerance and abs(p.end - b) <= tolerance:
                used.add(k)
                matched += 1
                break
    return PointsScore(reference=len(truth), detected=len(found), matched=matched)
