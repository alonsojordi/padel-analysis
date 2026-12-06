"""Stage ``track``: detections -> four identities (``tracks.json``) and play segments."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from padel.court.homography import Homography
from padel.players.detect_stage import Sample, load_samples
from padel.players.identity import Candidate, Frame, TrackResult, track_players

TRACKS_FILE = "tracks.json"
SEGMENTS_FILE = "segments.json"
MIN_SEEN_FOR_PLAY = 3  # identities seen in a sample for it to count as "playing"
MAX_GAP_S = 3.0
MIN_SEGMENT_S = 20.0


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
    return [
        Candidate(x=float(cx), y=float(cy), score=b[4], box=(b[0], b[1], b[2], b[3]))
        for (cx, cy), b in zip(court, sample.boxes, strict=True)
    ]


def play_segments(frames: list[Frame]) -> list[Segment]:
    """Intervals where at least MIN_SEEN_FOR_PLAY identities are seen, gaps merged."""
    active = [(f.t, sum(p.state == "seen" for p in f.players) >= MIN_SEEN_FOR_PLAY) for f in frames]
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
    result = track_players([(s.t, candidates_for(s, homography)) for s in samples])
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
