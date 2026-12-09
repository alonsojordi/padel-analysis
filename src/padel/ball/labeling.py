"""Hand-label the ball to fine-tune the ball model (ADR 0009).

A short window shows frames of a rally one after another; one click on the ball (or a key for
"not visible") per frame. Labels are stored by time and as fractions of the picture, so they do not
depend on the video size or frame rate, in ``ball_labels.csv`` in the match folder (never in the
repository).
"""

from __future__ import annotations

import csv
import itertools
import random
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import numpy.typing as npt

LABELS_FILE = "ball_labels.csv"
LABEL_FPS = 15.0  # frames shown per second of video
CLIP_SECONDS = 3.0
MAX_GAP_S = 0.2  # marks further apart than this are not interpolated

Image = npt.NDArray[np.uint8]


@dataclass(frozen=True)
class Label:
    t: float  # seconds from the start of the video
    x: float  # 0..1 across the picture (ignored when not visible)
    y: float  # 0..1 down the picture
    visible: bool


def choose_clips(starts: list[float], count: int, seed: int = 3) -> list[float]:
    """``count`` clip starts spread evenly over the candidate rally starts."""
    ordered = sorted(set(round(s, 1) for s in starts))
    if len(ordered) <= count:
        return ordered
    rng = random.Random(seed)  # noqa: S311 - sampling, not security
    chosen = []
    for k in range(count):
        lo = k * len(ordered) // count
        hi = (k + 1) * len(ordered) // count
        chosen.append(ordered[rng.randrange(lo, max(hi, lo + 1))])
    return chosen


def tile_spans(spans: list[tuple[float, float]], seconds: float = CLIP_SECONDS) -> list[float]:
    """Starts of consecutive ``seconds``-long clips covering each (start, end) stretch of play."""
    out: list[float] = []
    for start, end in spans:
        t = start
        while t + seconds <= end + 0.5 * seconds:
            out.append(round(t, 1))
            t += seconds
    return out


def save_labels(path: Path, labels: list[Label]) -> None:
    tmp = path.with_suffix(".part")
    with tmp.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["t", "x", "y", "visible"])
        for lab in sorted(labels, key=lambda lab: lab.t):
            writer.writerow([f"{lab.t:.3f}", f"{lab.x:.5f}", f"{lab.y:.5f}", int(lab.visible)])
    tmp.replace(path)


def load_labels(path: Path) -> list[Label]:
    if not path.is_file():
        return []
    with path.open(encoding="utf-8", newline="") as fh:
        return [
            Label(float(r["t"]), float(r["x"]), float(r["y"]), r["visible"] == "1")
            for r in csv.DictReader(fh)
        ]


def clip_done(labels: list[Label], start: float, seconds: float = CLIP_SECONDS) -> bool:
    """Has this clip been (at least mostly) labelled already?"""
    inside = sum(1 for lab in labels if start <= lab.t < start + seconds)
    return inside >= 0.8 * seconds * LABEL_FPS


def interpolate(labels: list[Label], step: float) -> list[Label]:
    """Fill the frames between two close visible marks (a ball flies in a nearly straight line
    over a few hundredths of a second). Marks further apart than ``MAX_GAP_S`` are left alone."""
    ordered = sorted(labels, key=lambda lab: lab.t)
    out = list(ordered)
    for a, b in itertools.pairwise(ordered):
        if not (a.visible and b.visible) or not (0 < b.t - a.t <= MAX_GAP_S):
            continue
        t = a.t + step
        while t < b.t - step / 2:
            f = (t - a.t) / (b.t - a.t)
            out.append(Label(round(t, 3), a.x + f * (b.x - a.x), a.y + f * (b.y - a.y), True))
            t += step
    return sorted(out, key=lambda lab: lab.t)


def run_labeling(
    frames_of: Callable[[float], list[tuple[float, Image]]],
    starts: list[float],
    path: Path,
) -> int:
    """Interactive loop (OpenCV window). Returns the number of labels saved in total."""
    import cv2

    labels = load_labels(path)
    state: dict[str, float | bool | None] = {"x": None, "y": None, "click": False}

    def on_mouse(event: int, x: int, y: int, _flags: int, _param: object) -> None:
        if event == cv2.EVENT_LBUTTONDOWN:
            state.update(x=x, y=y, click=True)

    window = "Marcar la bola"
    cv2.namedWindow(window, cv2.WINDOW_NORMAL)
    cv2.setMouseCallback(window, on_mouse)
    todo = [s for s in starts if not clip_done(labels, s)]
    try:
        for n, start in enumerate(todo, start=1):
            frames = frames_of(start)
            clip: list[Label] = []
            k = 0
            while 0 <= k < len(frames):
                t, image = frames[k]
                shown = image.copy()
                h, w = shown.shape[:2]
                prev = next((lab for lab in reversed(clip) if lab.visible), None)
                if prev is not None:
                    cv2.circle(shown, (int(prev.x * w), int(prev.y * h)), 14, (0, 200, 0), 1)
                cv2.putText(
                    shown,
                    f"Tramo {n}/{len(todo)} · foto {k + 1}/{len(frames)} · clic = bola · "
                    "n = no se ve · b = atrás · s = saltar tramo · q = guardar y salir",
                    (10, 24),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.6,
                    (0, 255, 255),
                    2,
                    cv2.LINE_AA,
                )
                state["click"] = False
                cv2.imshow(window, shown)
                action = None
                while action is None:
                    key = cv2.waitKey(30) & 0xFF
                    if state["click"]:
                        action = "mark"
                    elif key == ord("n"):
                        action = "none"
                    elif key == ord("b"):
                        action = "back"
                    elif key == ord("s"):
                        action = "skip"
                    elif key == ord("q"):
                        action = "quit"
                if action == "mark":
                    clip = [lab for lab in clip if lab.t != t]
                    clip.append(
                        Label(t, float(state["x"] or 0) / w, float(state["y"] or 0) / h, True)
                    )
                    k += 1
                elif action == "none":
                    clip = [lab for lab in clip if lab.t != t]
                    clip.append(Label(t, 0.0, 0.0, False))
                    k += 1
                elif action == "back":
                    k = max(k - 1, 0)
                    clip = [lab for lab in clip if lab.t < frames[k][0]]
                elif action == "skip":
                    clip = []
                    break
                else:
                    labels += clip
                    save_labels(path, labels)
                    return len(labels)
            labels += clip
            save_labels(path, labels)
    finally:
        cv2.destroyAllWindows()
    return len(labels)
