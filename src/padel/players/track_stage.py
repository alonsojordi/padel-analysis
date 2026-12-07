"""Stage ``track``: detections -> four identities (``tracks.json``) and play segments."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from pydantic import BaseModel, ConfigDict

from padel.court.homography import Homography
from padel.players.detect_stage import Sample, load_samples
from padel.players.identity import Candidate, Frame, TrackResult, track_players
from padel.players.lookmodel import build_look_models

TRACKS_FILE = "tracks.json"
SEGMENTS_FILE = "segments.json"
MIN_SEEN_FOR_PLAY = 3  # identities seen in a sample for it to count as "playing"
MAX_GAP_S = 4.0
MIN_SEGMENT_S = 20.0
COURT_MARGIN_M = 0.4  # people with their feet farther outside the court are not players
STATIC_CELL_M = 1.0
STATIC_MAX_SPREAD_M = 0.2
STATIC_FRACTION = 0.3  # a 1 m cell occupied in this share of all samples is a spectator


class Segment(BaseModel):
    """A stretch of time with the four players on court."""

    model_config = ConfigDict(frozen=True)

    start: float
    end: float
    seen_fraction: float
    doubtful_fraction: float


class Tracks(BaseModel):
    model_config = ConfigDict(frozen=True)

    result: TrackResult
    segments: list[Segment]


def candidates_for(sample: Sample, homography: Homography) -> list[Candidate]:
    """Court position of each detection's feet."""
    if not sample.boxes:
        return []
    feet = [((b[0] + b[2]) / 2, b[3]) for b in sample.boxes]
    court = homography.to_court(feet)
    looks = sample.looks or [None] * len(sample.boxes)
    return [
        Candidate(x=float(cx), y=float(cy), score=b[4], box=(b[0], b[1], b[2], b[3]), look=look)
        for (cx, cy), b, look in zip(court, sample.boxes, looks, strict=True)
        if -COURT_MARGIN_M <= cx <= 10 + COURT_MARGIN_M
        and -COURT_MARGIN_M <= cy <= 20 + COURT_MARGIN_M
    ]


def _cell(c: Candidate) -> tuple[int, int]:
    return int(c.x // STATIC_CELL_M), int(c.y // STATIC_CELL_M)


def static_cells(per_sample: list[list[Candidate]]) -> set[tuple[int, int]]:
    """Cells where someone is found in a large share of all samples AND hardly moves.

    Spectators sit still (feet jitter of a few centimetres); players, even when waiting, move
    around inside the cell. Both conditions are needed so that a player who often stands in the
    same area is not removed.
    """
    if not per_sample:
        return set()
    counts: dict[tuple[int, int], int] = {}
    points: dict[tuple[int, int], list[tuple[float, float]]] = {}
    for cands in per_sample:
        seen_here: set[tuple[int, int]] = set()
        for c in cands:
            cell = _cell(c)
            if cell not in seen_here:
                seen_here.add(cell)
                counts[cell] = counts.get(cell, 0) + 1
            points.setdefault(cell, []).append((c.x, c.y))
    fixed: set[tuple[int, int]] = set()
    for cell, n in counts.items():
        if n / len(per_sample) < STATIC_FRACTION:
            continue
        xs, ys = zip(*points[cell], strict=True)
        if max(float(np.std(xs)), float(np.std(ys))) <= STATIC_MAX_SPREAD_M:
            fixed.add(cell)
    return fixed


def _playing(frame: Frame) -> bool:
    """Enough identities seen with their feet inside the court lines (not at the bench)."""
    inside = sum(
        p.state == "seen"
        and p.x is not None
        and p.y is not None
        and 0 <= p.x <= 10
        and 0 <= p.y <= 20
        for p in frame.players
    )
    return inside >= MIN_SEEN_FOR_PLAY


def play_segments(frames: list[Frame]) -> list[Segment]:
    """Intervals where at least MIN_SEEN_FOR_PLAY identities are seen, gaps merged."""
    active = [(f.t, _playing(f)) for f in frames]
    spans: list[list[float]] = []  # [start, end, first_index, last_index]
    for index, (t, is_active) in enumerate(active):
        if not is_active:
            continue
        if spans and t - spans[-1][1] <= MAX_GAP_S:
            spans[-1][1] = t
            spans[-1][3] = index
        else:
            spans.append([t, t, index, index])
    segments: list[Segment] = []
    for start, end, first, last in spans:
        if end - start < MIN_SEGMENT_S:
            continue
        inside = frames[int(first) : int(last) + 1]
        cells = [p for f in inside for p in f.players]
        segments.append(
            Segment(
                start=start,
                end=end,
                seen_fraction=sum(p.state == "seen" for p in cells) / len(cells),
                doubtful_fraction=sum(p.doubtful for p in cells) / len(cells),
            )
        )
    return segments


def run_track(match_dir: Path, homography: Homography) -> Tracks:
    """Track identities over all detected chunks and write ``tracks.json``."""
    samples = load_samples(match_dir)
    per_sample = [candidates_for(s, homography) for s in samples]
    fixed = static_cells(per_sample)
    cleaned = [[c for c in cands if _cell(c) not in fixed] for cands in per_sample]
    models = build_look_models(cleaned)
    result = track_players(
        [(s.t, cands) for s, cands in zip(samples, cleaned, strict=True)], models
    )
    tracks = Tracks(result=result, segments=play_segments(result.frames))
    tmp = match_dir / (TRACKS_FILE + ".part")
    tmp.write_text(tracks.model_dump_json(), encoding="utf-8")
    tmp.replace(match_dir / TRACKS_FILE)
    (match_dir / SEGMENTS_FILE).write_text(
        json.dumps([s.model_dump() for s in tracks.segments], indent=2), encoding="utf-8"
    )
    return tracks


def load_tracks(match_dir: Path) -> Tracks | None:
    path = match_dir / TRACKS_FILE
    if not path.is_file():
        return None
    return Tracks.model_validate_json(path.read_text(encoding="utf-8"))
