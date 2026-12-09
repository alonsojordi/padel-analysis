"""Regression bench: compare every reference match with the last saved reference (task 2).

Per match the bench measures three things, all from the match folder (never the repository):

- identities, against ``identity_truth.csv`` (``t,x,y,person``): where a person was at a moment.
  The J1-J4 labels do not matter, only that each person always gets the same label. A row with no
  sample near its moment was not analysed (warm-up or a pause skipped on purpose, ADR 0007): it is
  left out and counted apart, never as a miss;
- points, against ``points_truth.csv`` (``start_s,end_s``);
- distance covered by each player (no real truth exists, so only changes are reported).

A change is blocked if identities drop more than ``MAX_IDENTITY_DROP`` or points drop by more than
``MAX_POINTS_DROP`` against the saved reference.
"""

from __future__ import annotations

import csv
import json
from dataclasses import asdict, dataclass, field
from itertools import permutations
from pathlib import Path

from padel.players.identity import PLAYER_IDS, Frame
from padel.video.frames import VideoSource

IDENTITY_TRUTH_FILE = "identity_truth.csv"
BASELINE_FILE = "regression_baseline.json"
MAX_IDENTITY_DROP = 0.02  # 2 percentage points
MAX_POINTS_DROP = 1
DISTANCE_WARNING = 0.05  # 5 %
MAX_FRAME_GAP_S = 0.6
MAX_MATCH_DIST_M = 1.5


@dataclass(frozen=True)
class TruthRow:
    t: float
    x: float
    y: float
    person: str


@dataclass
class Snapshot:
    """Numbers of one match at one moment of the code."""

    identity_correct: int | None = None
    identity_total: int | None = None
    points_matched: int | None = None
    points_reference: int | None = None
    points_detected: int | None = None
    distances_m: list[float] = field(default_factory=list)  # sorted, label-independent
    identity_skipped: int = 0  # truth rows at moments that were not analysed

    @property
    def identity_rate(self) -> float | None:
        if not self.identity_total:
            return None
        return (self.identity_correct or 0) / self.identity_total


def load_identity_truth(path: Path) -> list[TruthRow]:
    rows: list[TruthRow] = []
    with path.open(encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            person = (r.get("person") or "").strip()
            if person:
                rows.append(TruthRow(float(r["t"]), float(r["x"]), float(r["y"]), person))
    return rows


def nearest_frame(frames: list[Frame], row: TruthRow) -> Frame | None:
    """The sample closest to the row's moment, or ``None`` if that moment was not analysed."""
    best: Frame | None = None
    for f in frames:
        if abs(f.t - row.t) <= MAX_FRAME_GAP_S and (
            best is None or abs(f.t - row.t) < abs(best.t - row.t)
        ):
            best = f
    return best


def label_at(frames: list[Frame], row: TruthRow) -> str | None:
    """The identity the tracker gives to the person at that moment, or ``None``."""
    best = nearest_frame(frames, row)
    if best is None:
        return None
    nearest: tuple[float, str] | None = None
    for p in best.players:
        if p.state != "seen" or p.x is None or p.y is None:
            continue
        d = ((p.x - row.x) ** 2 + (p.y - row.y) ** 2) ** 0.5
        if d <= MAX_MATCH_DIST_M and (nearest is None or d < nearest[0]):
            nearest = (d, p.player_id)
    return nearest[1] if nearest else None


def analysed_rows(frames: list[Frame], truth: list[TruthRow]) -> list[TruthRow]:
    """Rows whose moment has a sample: the others fall in skipped warm-up or pauses."""
    return [row for row in truth if nearest_frame(frames, row) is not None]


def score_identity(frames: list[Frame], truth: list[TruthRow]) -> tuple[int, int]:
    """(correct, total) over the analysed rows: best one-to-one match of persons to labels.

    A row with a sample but no player near it counts as wrong.
    """
    truth = analysed_rows(frames, truth)
    counts: dict[tuple[str, str], int] = {}
    for row in truth:
        label = label_at(frames, row)
        if label is not None:
            counts[(row.person, label)] = counts.get((row.person, label), 0) + 1
    persons = sorted({p for p, _ in counts})[: len(PLAYER_IDS)]
    best = 0
    for labels in permutations(PLAYER_IDS, len(persons)):
        best = max(
            best, sum(counts.get((p, lab), 0) for p, lab in zip(persons, labels, strict=True))
        )
    return best, len(truth)


def compare(old: Snapshot, new: Snapshot) -> tuple[list[str], list[str]]:
    """(blocking problems, warnings) of ``new`` against the saved reference ``old``."""
    problems: list[str] = []
    warnings: list[str] = []
    if old.identity_rate is not None and new.identity_rate is not None:
        drop = old.identity_rate - new.identity_rate
        if drop > MAX_IDENTITY_DROP + 1e-9:
            problems.append(f"identidades {new.identity_rate:.0%} (antes {old.identity_rate:.0%})")
    if (
        old.points_matched is not None
        and new.points_matched is not None
        and old.points_matched - new.points_matched > MAX_POINTS_DROP
    ):
        problems.append(f"puntos {new.points_matched} (antes {old.points_matched})")
    if len(old.distances_m) == len(new.distances_m):
        for k, (a, b) in enumerate(zip(old.distances_m, new.distances_m, strict=True), 1):
            if a > 0 and abs(b - a) / a > DISTANCE_WARNING:
                warnings.append(f"distancia nº{k}: {b:.0f} m (antes {a:.0f} m)")
    return problems, warnings


def save_baseline(path: Path, snapshots: dict[str, Snapshot]) -> None:
    path.write_text(
        json.dumps({k: asdict(v) for k, v in snapshots.items()}, indent=2), encoding="utf-8"
    )


def load_baseline(path: Path) -> dict[str, Snapshot]:
    if not path.is_file():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    return {k: Snapshot(**v) for k, v in raw.items()}


def measure(
    match_dir: Path, retrack: bool = False, overrides: dict[str, float] | None = None
) -> Snapshot:
    """Measure one match from its folder. ``retrack`` first repeats the tracking stage."""
    from padel.core.match import load_match
    from padel.eval.points_eval import POINTS_TRUTH_FILE, load_truth, score_points
    from padel.metrics.physical import compute_metrics
    from padel.metrics.positions import build_positions
    from padel.players.track_stage import Tracks, load_tracks, run_track
    from padel.points.audio import AUDIO_FILE, load_hits
    from padel.points.segment import find_points

    if retrack:
        from padel.court.calibration import load_calibration

        calibration = load_calibration(match_dir)
        if calibration is None:
            raise FileNotFoundError("calibración")
        tracks: Tracks | None = run_track(match_dir, calibration.homography, overrides)
    else:
        tracks = load_tracks(match_dir)
    if tracks is None or load_match(match_dir) is None:
        raise FileNotFoundError("seguimiento")
    snap = Snapshot()
    truth_file = match_dir / IDENTITY_TRUTH_FILE
    if truth_file.is_file():
        rows = load_identity_truth(truth_file)
        snap.identity_correct, snap.identity_total = score_identity(tracks.result.frames, rows)
        snap.identity_skipped = len(rows) - snap.identity_total
    pos = build_positions(tracks)
    snap.distances_m = sorted(round(m.distance_m, 1) for m in compute_metrics(pos).players)
    wav = match_dir / AUDIO_FILE
    hits = load_hits(wav) if wav.is_file() else None
    found = find_points(pos, hits)
    snap.points_detected = len(found)
    points_file = match_dir / POINTS_TRUTH_FILE
    if points_file.is_file():
        score = score_points(found, load_truth(points_file))
        snap.points_matched, snap.points_reference = score.matched, score.reference
    return snap


def export_truth(match_dir: Path, video: VideoSource, count: int = 24) -> Path:
    """Pictures with the four boxes plus ``identity_truth.csv`` to fill in the ``person`` column."""
    import random

    import cv2
    import numpy as np

    from padel.players.debug_video import draw_frame
    from padel.players.track_stage import load_tracks

    tracks = load_tracks(match_dir)
    if tracks is None:
        raise FileNotFoundError("seguimiento")
    frames = [
        f
        for f in tracks.result.frames
        if any(s.start <= f.t <= s.end for s in tracks.segments)
        and sum(p.state == "seen" for p in f.players) >= 3
    ]
    chosen = sorted(random.Random(7).sample(frames, min(count, len(frames))), key=lambda f: f.t)  # noqa: S311
    out_dir = match_dir / "identity_truth_images"
    out_dir.mkdir(exist_ok=True)
    path = match_dir / IDENTITY_TRUTH_FILE
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["t", "x", "y", "label", "person", "image"])
        for n, frame in enumerate(chosen, start=1):
            image = video.frame_at(frame.t)
            if image is None:
                continue
            name = f"truth_{n:02d}.jpg"
            drawn = draw_frame(np.asarray(image, dtype=np.uint8), frame, in_play=True)
            cv2.imwrite(str(out_dir / name), drawn)
            for p in frame.players:
                if p.state == "seen" and p.x is not None and p.y is not None:
                    writer.writerow(
                        [f"{frame.t:.1f}", f"{p.x:.2f}", f"{p.y:.2f}", p.player_id, "", name]
                    )
    return path
