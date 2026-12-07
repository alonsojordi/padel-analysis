"""Optional debug video: boxes and identities drawn on the proxy (stays in the work folder)."""

from __future__ import annotations

import bisect
from collections.abc import Callable
from pathlib import Path

import cv2
import numpy as np

from padel.players.identity import Frame
from padel.players.track_stage import Segment
from padel.vision.detector import Image

ProgressFn = Callable[[int, int], None]
DEBUG_VIDEO = "tracking_debug.mp4"
GREEN, YELLOW, GREY = (0, 220, 0), (0, 220, 255), (160, 160, 160)


def draw_frame(image: Image, frame: Frame, in_play: bool) -> Image:
    """Copy of ``image`` with one box per identity: green = seen, yellow = doubtful."""
    out = image.copy()
    for p in frame.players:
        if p.state != "seen" or p.box is None:
            continue
        color = YELLOW if p.doubtful else GREEN
        x1, y1, x2, y2 = (round(v) for v in p.box)
        cv2.rectangle(out, (x1, y1), (x2, y2), color, 2)
        cv2.putText(
            out, p.player_id, (x1, max(y1 - 6, 12)), cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2
        )
    minutes, seconds = divmod(int(frame.t), 60)
    label = f"{minutes:02d}:{seconds:02d} " + ("juego" if in_play else "fuera de juego")
    cv2.putText(out, label, (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, GREY, 2)
    return out


def write_debug_video(
    match_dir: Path,
    proxy: Path,
    frames: list[Frame],
    segments: list[Segment],
    source_fps: int,
    progress: ProgressFn | None = None,
) -> Path:
    """Write the debug video, one picture per tracked sample."""
    out_path = match_dir / DEBUG_VIDEO
    cap = cv2.VideoCapture(str(proxy))
    try:
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        step = (frames[1].t - frames[0].t) if len(frames) > 1 else 0.2
        writer = cv2.VideoWriter(
            str(out_path),
            cv2.VideoWriter.fourcc(*"mp4v"),
            max(1.0 / step, 1.0),
            (width, height),
        )
        starts = [s.start for s in segments]
        ends = [s.end for s in segments]
        try:
            for n, frame in enumerate(frames, start=1):
                cap.set(cv2.CAP_PROP_POS_FRAMES, round(frame.t * source_fps))
                ok, image = cap.read()
                if not ok:
                    break
                k = bisect.bisect_right(starts, frame.t) - 1
                in_play = k >= 0 and frame.t <= ends[k]
                writer.write(draw_frame(np.asarray(image, dtype=np.uint8), frame, in_play))
                if progress:
                    progress(n, len(frames))
        finally:
            writer.release()
    finally:
        cap.release()
    return out_path
