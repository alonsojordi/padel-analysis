"""Stage ``track``: detections -> four identities (``tracks.json``) and play segments."""

from __future__ import annotations

import itertools
import json
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import numpy as np
from pydantic import BaseModel, ConfigDict

from padel.core.start import load_start
from padel.court.homography import Homography
from padel.court.stabilise import CameraMotion, load_motion
from padel.players import identity, lookmodel, tracklets
from padel.players.anchors import (
    forced_owners,
    load_anchors,
    load_models,
    models_from_anchors,
    save_models,
)
from padel.players.appearance import Look, distance
from padel.players.detect_stage import Sample, load_samples
from padel.players.identity import PLAYER_IDS, Candidate, Frame, TrackResult, track_players
from padel.players.lookmodel import build_look_models
from padel.players.tracklets import Tracklet, build_tracklets, track_with_models

TRACKS_FILE = "tracks.json"
SEGMENTS_FILE = "segments.json"
MIN_SEEN_FOR_PLAY = 3  # identities seen in a sample for it to count as "playing"
MAX_GAP_S = 4.0
MIN_SEGMENT_S = 20.0
COURT_MARGIN_M = 0.4  # people with their feet farther outside the court are not players
POST_ZONE_M = 1.0  # along the net, either side
POST_EDGE_M = 0.3  # distance from the sideline
STATIC_CELL_M = 1.0
STATIC_MAX_SPREAD_M = 99.0  # any spread: a 1 m cell this busy is not a player
FINE_CELL_M = 0.5  # second, finer pass for objects that flicker in and out of detection
FINE_FRACTION = 0.08
FINE_SPREAD_M = 0.08
COLOUR_SEEDS = 1  # outer attempts; the grouping ensemble already tries 8 starts (ADR 0006)
STATIC_FRACTION = 0.2  # a 1 m cell occupied in this share of all samples is a spectator


class Segment(BaseModel):
    """A stretch of time with the four players on court."""

    model_config = ConfigDict(frozen=True)

    start: float
    end: float
    seen_fraction: float
    doubtful_fraction: float


class TrackReport(BaseModel):
    """Automatic quality numbers of a tracking run (no manual check needed)."""

    model_config = ConfigDict(frozen=True)

    models_found: bool
    model_distances: dict[str, float]  # colour distance between each pair of players
    colour_coherence: float  # share of labelled detections whose own colour model is the closest
    seen_fraction: dict[str, float]  # share of samples each identity was seen
    play_fraction: float  # share of the match inside play segments
    doubtful_fraction: float
    hot_cells: dict[str, list[str]] = {}  # per identity: most visited 1 m cells (x,y: share)


class Tracks(BaseModel):
    model_config = ConfigDict(frozen=True)

    result: TrackResult
    segments: list[Segment]
    report: TrackReport | None = None


def candidates_for(
    sample: Sample, homography: Homography, motion: CameraMotion | None = None
) -> list[Candidate]:
    """Court position of each detection's feet (corrected for camera drift if measured)."""
    if not sample.boxes:
        return []
    feet = [((b[0] + b[2]) / 2, b[3]) for b in sample.boxes]
    if motion is not None:
        feet = [(float(x), float(y)) for x, y in motion.correct(sample.t, np.array(feet))]
    court = homography.to_court(feet)
    looks = sample.looks or [None] * len(sample.boxes)
    return [
        Candidate(x=float(cx), y=float(cy), score=b[4], box=(b[0], b[1], b[2], b[3]), look=look)
        for (cx, cy), b, look in zip(court, sample.boxes, looks, strict=True)
        if -COURT_MARGIN_M <= cx <= 10 + COURT_MARGIN_M
        and -COURT_MARGIN_M <= cy <= 20 + COURT_MARGIN_M
        and not _at_net_post(float(cx), float(cy))
    ]


def _at_net_post(x: float, y: float) -> bool:
    """The net posts stand at the sidelines and are sometimes detected as people."""
    return abs(y - 10.0) <= POST_ZONE_M and (x <= POST_EDGE_M or x >= 10.0 - POST_EDGE_M)


def _looks_like_a_player(c: Candidate, models: dict[str, Look]) -> bool:
    return (
        c.look is None or min(distance(m, c.look) for m in models.values()) <= identity.LOOK_ACCEPT
    )


def _cell(c: Candidate, size: float = STATIC_CELL_M) -> tuple[int, int]:
    return int(c.x // size), int(c.y // size)


def static_cells(
    per_sample: list[list[Candidate]],
    size: float = STATIC_CELL_M,
    fraction: float = STATIC_FRACTION,
    spread: float = STATIC_MAX_SPREAD_M,
) -> set[tuple[int, int]]:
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
            cell = _cell(c, size)
            if cell not in seen_here:
                seen_here.add(cell)
                counts[cell] = counts.get(cell, 0) + 1
            points.setdefault(cell, []).append((c.x, c.y))
    fixed: set[tuple[int, int]] = set()
    for cell, n in counts.items():
        if n / len(per_sample) < fraction:
            continue
        xs, ys = zip(*points[cell], strict=True)
        if max(float(np.std(xs)), float(np.std(ys))) <= spread:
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


def _report(
    models: dict[str, Look] | None, result: TrackResult, segments: list[Segment]
) -> TrackReport:
    frames = result.frames
    seen = {pid: 0 for pid in PLAYER_IDS}
    judged = coherent = doubtful = labelled = 0
    for f in frames:
        for p in f.players:
            if p.state == "seen":
                seen[p.player_id] += 1
                labelled += 1
                doubtful += p.doubtful
                if p.look_own is not None and p.look_best is not None:
                    judged += 1
                    coherent += p.look_own <= p.look_best + 1e-9
    total = max(len(frames), 1)
    duration = (frames[-1].t - frames[0].t) if len(frames) > 1 else 0.0
    distances = {}
    if models:
        for a, b in itertools.combinations(PLAYER_IDS, 2):
            distances[f"{a}-{b}"] = round(distance(models[a], models[b]), 3)
    hot: dict[str, list[str]] = {}
    for pid in PLAYER_IDS:
        cells: dict[tuple[int, int], int] = {}
        for f in frames:
            for p in f.players:
                if p.player_id == pid and p.state == "seen" and p.x is not None and p.y is not None:
                    key = (int(p.x // 1), int(p.y // 1))
                    cells[key] = cells.get(key, 0) + 1
        top = sorted(cells.items(), key=lambda kv: -kv[1])[:3]
        hot[pid] = [f"({k[0]},{k[1]}): {v / max(seen[pid], 1):.0%}" for k, v in top]
    return TrackReport(
        models_found=models is not None,
        model_distances=distances,
        colour_coherence=coherent / judged if judged else 0.0,
        seen_fraction={k: v / total for k, v in seen.items()},
        play_fraction=sum(s.end - s.start for s in segments) / duration if duration else 0.0,
        doubtful_fraction=doubtful / labelled if labelled else 0.0,
        hot_cells=hot,
    )


@contextmanager
def tuning(overrides: dict[str, float] | None) -> Iterator[None]:
    """Temporarily change tracking constants (developer sweeps only)."""
    targets = {
        "BIG_BOX": lookmodel,
        "COLOUR_SEEDS": sys.modules[__name__],
        "PAIR_NAMING": lookmodel,
        "ENSEMBLE": lookmodel,
        "STARTS": lookmodel,
        "APPEARANCE_WEIGHT_M": identity,
        "LOOK_ACCEPT": identity,
        "ACCEPT": tracklets,
        "SEPARATION_M": tracklets,
        "MOTIONLESS_EXTENT_M": tracklets,
        "REFINE_ROUNDS": tracklets,
        "POSITION_WEIGHT": tracklets,
        "POSITION_TAU_S": tracklets,
        "LINK_BASE_M": tracklets,
        "COURT_MARGIN_M": sys.modules[__name__],
        "MIN_SEEN_FOR_PLAY": sys.modules[__name__],
        "MAX_GAP_S": sys.modules[__name__],
        "STATIC_FRACTION": sys.modules[__name__],
    }
    saved: dict[str, float] = {}
    try:
        for name, value in (overrides or {}).items():
            if name not in targets:
                raise ValueError(f"ajuste desconocido: {name}")
            saved[name] = getattr(targets[name], name)
            setattr(targets[name], name, value)
        yield
    finally:
        for name, value in saved.items():
            setattr(targets[name], name, value)


def run_track(
    match_dir: Path, homography: Homography, overrides: dict[str, float] | None = None
) -> Tracks:
    """Track identities over all detected chunks and write ``tracks.json``."""
    with tuning(overrides):
        return _run_track(match_dir, homography)


def prepare_timeline(
    match_dir: Path, homography: Homography, seed: int = 0
) -> tuple[list[tuple[float, list[Candidate]]], dict[str, Look] | None]:
    """Candidates per sample without fixed objects or non-players, and the colour models."""
    samples = load_samples(match_dir)
    motion = load_motion(match_dir)
    per_sample = [candidates_for(s, homography, motion) for s in samples]
    coarse = static_cells(per_sample)
    fine = static_cells(per_sample, FINE_CELL_M, FINE_FRACTION, FINE_SPREAD_M)
    cleaned = [
        [c for c in cands if _cell(c) not in coarse and _cell(c, FINE_CELL_M) not in fine]
        for cands in per_sample
    ]
    start = load_start(match_dir)
    if start > 0:  # the warm-up is not the match: no colours are learned from it
        cleaned = [[] if s.t < start else cands for s, cands in zip(samples, cleaned, strict=True)]
    anchors = load_anchors(match_dir)
    models = None
    if anchors:
        timeline_all = [(s.t, cands) for s, cands in zip(samples, cleaned, strict=True)]
        models = models_from_anchors(build_tracklets(timeline_all), anchors)
        if models is not None:
            save_models(match_dir, models)
    if models is None:
        models = load_models(match_dir)  # colours copied from another part of the same match
    if models is None:
        models = build_look_models(cleaned, seed=seed)
    timeline = [(s.t, cands) for s, cands in zip(samples, cleaned, strict=True)]
    if models:
        timeline = [
            (t, [c for c in cands if _looks_like_a_player(c, models)]) for t, cands in timeline
        ]
    return timeline, models


def _attempt(match_dir: Path, homography: Homography, seed: int) -> Tracks:
    accepted, models = prepare_timeline(match_dir, homography, seed)
    anchors = load_anchors(match_dir)

    def forced_for(trks: list[Tracklet]) -> dict[int, str]:
        return forced_owners(trks, anchors)

    result = (
        track_with_models(accepted, models, forced_for if anchors else None, refine=not anchors)
        if models
        else track_players(accepted)
    )
    segments = play_segments(result.frames)
    return Tracks(result=result, segments=segments, report=_report(models, result, segments))


def _run_track(match_dir: Path, homography: Homography) -> Tracks:
    """Try several colour groupings and keep the most coherent one (ADR 0007).

    The grouping of clothing colours starts from random seeds, and a poor start can mix two
    players for the whole match. The run whose labels best agree with each player's colour
    (``colour_coherence``) was the most accurate in the test matches, so it is kept.
    """
    tracks = _attempt(match_dir, homography, 0)
    if tracks.report is not None and tracks.report.models_found:
        for seed in range(1, int(COLOUR_SEEDS)):
            other = _attempt(match_dir, homography, seed)
            if (
                other.report is not None
                and other.report.colour_coherence > tracks.report.colour_coherence
            ):
                tracks = other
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
