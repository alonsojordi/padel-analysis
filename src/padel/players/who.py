"""Who is who, for the web (flow F4, task A2): pictures to confirm and what is stored.

The user sees ``WHO_COUNT`` pictures with numbered boxes (1 = leftmost) and says which player
each number is. Pictures and answers stay in the match folder, never in the repository, and are
only shown by the local web page. The maths (pinning people to identities) lives in
``anchors.py``; here is only the bookkeeping around it.
"""

from __future__ import annotations

import json
from pathlib import Path

from padel.players.anchors import (
    ANCHOR_DIR,
    ANCHORS_FILE,
    LOOKS_FILE,
    anchor_from_answer,
    choose_anchor_frames,
    export_anchor_images,
    load_anchors,
    numbered_order,
    save_anchors,
)
from padel.players.identity import PLAYER_IDS, Frame
from padel.players.track_stage import Tracks
from padel.video.frames import VideoSource

WHO_COUNT = 6  # pictures shown ("from scratch" gave 90 % and 98 % identity accuracy)
MIN_CONFIRMED = 3  # pictures the user must confirm
IMAGES_FILE = "quien_imagenes.json"
SKIP_FILE = "quien_omitido.json"
EXIT_WHO = 10  # exit code of the worker: it stopped to wait for the user


class WhoError(Exception):
    """The answers cannot be used. The message is in Spanish and safe to show."""


def is_confirmed(match_dir: Path) -> bool:
    """Identities were confirmed (or the user chose to go on without)."""
    return bool(load_anchors(match_dir)) or (match_dir / SKIP_FILE).is_file()


def prepare(match_dir: Path, tracks: Tracks, video: VideoSource, start: float) -> int:
    """Write the pictures to confirm; returns how many there are."""
    for old in (match_dir / ANCHOR_DIR).glob("quien_*.jpg"):
        old.unlink()
    frames = choose_anchor_frames(tracks, WHO_COUNT, start)
    images = export_anchor_images(match_dir, video, frames, show_ids=False)
    listing = [{"file": path.name, "t": frame.t} for frame, path in images]
    (match_dir / IMAGES_FILE).write_text(json.dumps(listing), encoding="utf-8")
    return len(listing)


def load_images(match_dir: Path) -> list[dict[str, object]]:
    try:
        data = json.loads((match_dir / IMAGES_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return data if isinstance(data, list) else []


def clean_answers(raw: object, count: int) -> list[list[str] | None]:
    """One entry per picture: ``None`` (skipped) or the identity of each of the 4 numbers."""
    if not isinstance(raw, list) or len(raw) != count:
        raise WhoError("Faltan respuestas.")
    out: list[list[str] | None] = []
    for item in raw:
        if item is None:
            out.append(None)
        elif (
            isinstance(item, list)
            and len(item) == len(PLAYER_IDS)
            and sorted(str(i) for i in item) == sorted(PLAYER_IDS)
        ):
            out.append([str(i) for i in item])
        else:
            raise WhoError("Cada imagen debe usar J1, J2, J3 y J4 una sola vez.")
    if sum(a is not None for a in out) < min(MIN_CONFIRMED, count):
        raise WhoError(f"Confirma al menos {MIN_CONFIRMED} imágenes.")
    return out


def save_confirmation(match_dir: Path, tracks: Tracks, raw_answers: object) -> int:
    """Store the answers as anchors. Returns how many pictures were confirmed."""
    listing = load_images(match_dir)
    answers = clean_answers(raw_answers, len(listing))
    by_time = {round(f.t, 6): f for f in tracks.result.frames}
    anchors = []
    for entry, answer in zip(listing, answers, strict=True):
        if answer is None:
            continue
        t = entry.get("t")
        frame: Frame | None = (
            by_time.get(round(float(t), 6)) if isinstance(t, int | float) else None
        )
        if frame is None or len(numbered_order(frame)) != len(PLAYER_IDS):
            raise WhoError("Las imágenes ya no corresponden al partido. Vuelve a procesarlo.")
        anchors.append(anchor_from_answer(frame, answer))
    save_anchors(match_dir, anchors)
    (match_dir / SKIP_FILE).unlink(missing_ok=True)
    return len(anchors)


def skip(match_dir: Path) -> None:
    """Go on without confirming (when there are too few good moments)."""
    (match_dir / SKIP_FILE).write_text("{}", encoding="utf-8")


def reset(match_dir: Path) -> None:
    """Forget the confirmations so they are asked again."""
    for name in (ANCHORS_FILE, LOOKS_FILE, IMAGES_FILE, SKIP_FILE):
        (match_dir / name).unlink(missing_ok=True)
    for old in (match_dir / ANCHOR_DIR).glob("quien_*.jpg"):
        old.unlink()
