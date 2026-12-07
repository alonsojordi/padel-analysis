"""Identity checks: random moments where each identity is verified by a person (or by Claude)."""

from __future__ import annotations

import csv
import random
from pathlib import Path

import cv2
import numpy as np

from padel.players.debug_video import draw_frame
from padel.players.identity import PLAYER_IDS
from padel.players.track_stage import Tracks

CHECKS_DIR = "identity_checks"
CHECKS_FILE = "identity_checks.csv"
VERDICTS = frozenset({"ok", "mal", "no_visible"})


def export_samples(
    match_dir: Path, proxy: Path, tracks: Tracks, source_fps: int, count: int = 20, seed: int = 1
) -> Path:
    """Write ``count`` annotated pictures at random moments of play and a blank CSV."""
    frames = [
        f
        for f in tracks.result.frames
        if any(s.start <= f.t <= s.end for s in tracks.segments)
        and sum(p.state == "seen" for p in f.players) >= 1
    ]
    rng = random.Random(seed)  # noqa: S311 - sampling, not security
    chosen = sorted(rng.sample(frames, min(count, len(frames))), key=lambda f: f.t)
    out_dir = match_dir / CHECKS_DIR
    out_dir.mkdir(exist_ok=True)
    cap = cv2.VideoCapture(str(proxy))
    try:
        for n, frame in enumerate(chosen, start=1):
            cap.set(cv2.CAP_PROP_POS_FRAMES, round(frame.t * source_fps))
            ok, image = cap.read()
            if ok:
                drawn = draw_frame(np.asarray(image, dtype=np.uint8), frame, in_play=True)
                cv2.imwrite(str(out_dir / f"check_{n:02d}.jpg"), drawn)
    finally:
        cap.release()
    path = match_dir / CHECKS_FILE
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["check", "t", *PLAYER_IDS])
        for n, frame in enumerate(chosen, start=1):
            writer.writerow([n, f"{frame.t:.1f}", "", "", "", ""])
    return path


def score_checks(path: Path) -> tuple[int, int]:
    """Return (correct, judged) over the verdicts ``ok``/``mal``; ``no_visible`` is skipped."""
    correct = judged = 0
    with path.open(newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            for pid in PLAYER_IDS:
                verdict = (row.get(pid) or "").strip()
                if verdict not in VERDICTS:
                    continue
                if verdict == "no_visible":
                    continue
                judged += 1
                correct += verdict == "ok"
    return correct, judged
