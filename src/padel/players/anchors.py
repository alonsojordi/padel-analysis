"""Who is who: the user confirms the identities on a few pictures (flow F4).

Only needed when two partners dress alike, because then the colour cannot tell them apart.
A few moments where all four players stand apart are shown with numbered boxes; the user says
which player each box is. Those moments pin the identities of the people standing there, and the
rest of the match follows from the usual tracking. The answers are stored in the match folder
(``identity_anchors.json``), never in the repository.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import TYPE_CHECKING

import cv2
import numpy as np
from pydantic import BaseModel, ConfigDict

from padel.players.appearance import Look, mean_look
from padel.players.identity import PLAYER_IDS, Frame, PlayerState
from padel.players.tracklets import Tracklet
from padel.video.frames import VideoSource
from padel.vision.detector import Image

if TYPE_CHECKING:
    from padel.players.track_stage import Tracks

ANCHORS_FILE = "identity_anchors.json"
ANCHOR_DIR = "identity_anchors"
MIN_APART_M = 2.5  # all four players at least this far from each other
MATCH_DIST_M = 1.0  # a tracklet counts as "the person in the box" within this distance
MATCH_TIME_S = 0.3


class AnchorPlayer(BaseModel):
    model_config = ConfigDict(frozen=True)

    player_id: str
    x: float
    y: float


class Anchor(BaseModel):
    model_config = ConfigDict(frozen=True)

    t: float
    players: list[AnchorPlayer]


def load_anchors(match_dir: Path) -> list[Anchor]:
    path = match_dir / ANCHORS_FILE
    if not path.is_file():
        return []
    return [Anchor.model_validate(a) for a in json.loads(path.read_text(encoding="utf-8"))]


def save_anchors(match_dir: Path, anchors: list[Anchor]) -> None:
    path = match_dir / ANCHORS_FILE
    tmp = path.with_suffix(".part")
    tmp.write_text(json.dumps([a.model_dump() for a in anchors], indent=2), encoding="utf-8")
    tmp.replace(path)


def _all_apart(frame: Frame) -> bool:
    seen = [p for p in frame.players if p.state == "seen" and p.x is not None and p.y is not None]
    if len(seen) < len(PLAYER_IDS):
        return False
    return all(
        math.hypot((a.x or 0) - (b.x or 0), (a.y or 0) - (b.y or 0)) >= MIN_APART_M
        for i, a in enumerate(seen)
        for b in seen[i + 1 :]
    )


def choose_anchor_frames(tracks: Tracks, count: int = 3, min_t: float = 0.0) -> list[Frame]:
    """Frames in play with the four players clearly apart, spread over the match."""
    in_play = [
        f
        for f in tracks.result.frames
        if f.t >= min_t
        and any(s.start <= f.t <= s.end for s in tracks.segments)
        and all(p.state == "seen" and not p.doubtful for p in f.players)
        and _all_apart(f)
    ]
    if not in_play or count <= 0:
        return []
    picks = []
    for k in range(min(count, len(in_play))):
        picks.append(in_play[(2 * k + 1) * len(in_play) // (2 * min(count, len(in_play)))])
    return picks


def numbered_order(frame: Frame) -> list[tuple[int, str, tuple[float, float, float, float]]]:
    """Boxes left to right: (number, identity now, box). Numbers are what the user sees."""
    return [
        (n, p.player_id, p.box)
        for n, p in enumerate(_boxed_players(frame), start=1)
        if p.box is not None
    ]


def render_frame(image: Image, frame: Frame, show_ids: bool = True) -> Image:
    """The picture with a number (1 = leftmost) and the identity guessed so far on each player."""
    out = np.asarray(image, dtype=np.uint8).copy()
    for n, pid, (x1, y1, x2, y2) in numbered_order(frame):
        cv2.rectangle(out, (round(x1), round(y1)), (round(x2), round(y2)), (0, 220, 255), 3)
        cv2.putText(
            out,
            f"{n}={pid}" if show_ids else str(n),
            (round((x1 + x2) / 2) - 50, max(round(y1) - 10, 36)),
            cv2.FONT_HERSHEY_SIMPLEX,
            1.2,
            (0, 220, 255),
            4,
        )
    return out


def export_anchor_images(
    match_dir: Path, video: VideoSource, frames: list[Frame], show_ids: bool = True
) -> list[tuple[Frame, Path]]:
    out_dir = match_dir / ANCHOR_DIR
    out_dir.mkdir(exist_ok=True)
    result = []
    for n, frame in enumerate(frames, start=1):
        image = video.frame_at(frame.t)
        if image is None:
            continue
        path = out_dir / f"quien_{n}.jpg"
        cv2.imwrite(str(path), render_frame(image, frame, show_ids))
        result.append((frame, path))
    return result


def anchor_from_answer(frame: Frame, answer: list[str]) -> Anchor:
    """``answer[i]`` is the real identity of box number ``i + 1``."""
    players = [
        AnchorPlayer(player_id=answer[n], x=p.x or 0.0, y=p.y or 0.0)
        for n, p in enumerate(_boxed_players(frame))
    ]
    return Anchor(t=frame.t, players=players)


def _boxed_players(frame: Frame) -> list[PlayerState]:
    boxes = [p for p in frame.players if p.state == "seen" and p.box is not None]
    boxes.sort(key=lambda p: (p.box[0] + p.box[2]) / 2 if p.box else 0.0)
    return boxes


def forced_owners(tracklets: list[Tracklet], anchors: list[Anchor]) -> dict[int, str]:
    """Tracklet index -> identity for the people standing in the confirmed pictures."""
    forced: dict[int, str] = {}
    for anchor in anchors:
        for ap in anchor.players:
            best, best_d = None, MATCH_DIST_M
            for k, trk in enumerate(tracklets):
                for t, c in trk.members:
                    if abs(t - anchor.t) > MATCH_TIME_S:
                        continue
                    d = math.hypot(c.x - ap.x, c.y - ap.y)
                    if d < best_d:
                        best, best_d = k, d
            if best is not None and best not in forced:
                forced[best] = ap.player_id
    return forced


def models_from_anchors(tracklets: list[Tracklet], anchors: list[Anchor]) -> dict[str, Look] | None:
    """Colour model of each player from the whole stretch of the people named in the pictures.

    The person named in a picture is followed for as long as the tracking holds (it is cut when
    two people come close), so every player gets many looks, not just one instant. Used when the
    program's own grouping of clothing colours is not reliable. Needs every player named at least
    once; otherwise ``None`` and the automatic models stay.
    """
    forced = forced_owners(tracklets, anchors)
    looks: dict[str, list[Look]] = {pid: [] for pid in PLAYER_IDS}
    for k, pid in forced.items():
        looks[pid].extend(c.look for _, c in tracklets[k].members if c.look is not None)
    if any(not v for v in looks.values()):
        return None
    return {pid: mean_look(v) for pid, v in looks.items()}


LOOKS_FILE = "look_models.json"


def save_models(match_dir: Path, models: dict[str, Look]) -> None:
    path = match_dir / LOOKS_FILE
    path.write_text(json.dumps({k: list(v) for k, v in models.items()}), encoding="utf-8")


def load_models(match_dir: Path) -> dict[str, Look] | None:
    path = match_dir / LOOKS_FILE
    if not path.is_file():
        return None
    raw = json.loads(path.read_text(encoding="utf-8"))
    return {k: tuple(v) for k, v in raw.items()}
