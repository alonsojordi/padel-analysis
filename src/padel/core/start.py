"""Where the match really starts (recordings that begin with the warm-up).

Stored per match in ``match_start.json`` (seconds). Stats, points and heat maps ignore what comes
before. Absent file = the whole video counts.
"""

from __future__ import annotations

import json
from pathlib import Path

START_FILE = "match_start.json"


def load_start(match_dir: Path) -> float:
    path = match_dir / START_FILE
    if not path.is_file():
        return 0.0
    return float(json.loads(path.read_text(encoding="utf-8")).get("start_s", 0.0))


def save_start(match_dir: Path, start_s: float) -> Path:
    path = match_dir / START_FILE
    path.write_text(json.dumps({"start_s": start_s}), encoding="utf-8")
    return path


def parse_time(text: str) -> float:
    """``6:50`` or ``1:06:50`` or plain seconds -> seconds."""
    parts = [float(p) for p in text.strip().split(":")]
    seconds = 0.0
    for p in parts:
        seconds = seconds * 60 + p
    return seconds
