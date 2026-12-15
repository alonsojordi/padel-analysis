"""Run the ball baseline on a short stretch of a match and prepare the check sheet (T-61)."""

from __future__ import annotations

import csv
import json
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

import cv2
import numpy as np

from padel.ball.classical import BallObservation, BallTracker, ClassicalBallTracker, Image
from padel.court.homography import Homography
from padel.video.frames import VideoSource

BALL_DIR = "ball_check"
SAMPLES_WITH_BALL = 16
SAMPLES_WITHOUT_BALL = 6
ZOOM = 4
HALF = 40  # half-size in pixels of the zoomed window


class BallMethodError(Exception):
    """The requested ball method is unknown or its model is missing."""


def make_tracker(method: str, models_dir: Path, engine: str = "cpu") -> BallTracker:
    """``clasico`` (frame difference + Kalman) or ``tracknet`` (exported TrackNetV3)."""
    if method == "clasico":
        return ClassicalBallTracker()
    if method == "tracknet":
        from padel.ball.tracknet import TrackNetBallTracker

        model = models_dir / "tracknet-v3.onnx"
        if not model.is_file():
            raise BallMethodError("Falta tracknet-v3.onnx: ver scripts/export_tracknet.py.")
        if engine not in ("cpu", "openvino", "hybrid"):
            raise BallMethodError("El motor es cpu, openvino o hybrid.")
        from padel.ball.tracknet import open_sessions

        return TrackNetBallTracker(model, sessions=open_sessions(model, engine))
    raise BallMethodError("El método es clasico o tracknet.")


@dataclass(frozen=True)
class BallStats:
    frames: int
    seen: int  # frames where a candidate was linked to the track
    predicted: int  # frames bridged by the filter
    seen_near: int
    seen_far: int
    near_frames: int  # frames where the track was in the near half
    far_frames: int

    @property
    def seen_fraction(self) -> float:
        return self.seen / self.frames if self.frames else 0.0


def read_segment(
    video: VideoSource, start_s: float, seconds: float, fps: float
) -> tuple[list[Image], float]:
    """Every frame of the stretch at ``fps`` (the ball is tracked frame by frame)."""
    frames = [np.asarray(frame, dtype=np.uint8) for _, frame in video.window(start_s, seconds, fps)]
    return frames, float(fps)


def summarise(obs: list[BallObservation], n_frames: int, net_y: float) -> BallStats:
    seen = [o for o in obs if o.seen]
    near = [o for o in obs if o.y > net_y]
    far = [o for o in obs if o.y <= net_y]
    return BallStats(
        frames=n_frames,
        seen=len(seen),
        predicted=len(obs) - len(seen),
        seen_near=sum(o.seen for o in near),
        seen_far=sum(o.seen for o in far),
        near_frames=len(near),
        far_frames=len(far),
    )


def sample_frame(frame: Image, point: tuple[float, float] | None) -> Image:
    """Frame with a circle on the proposed ball and a zoomed window in the corner."""
    img = frame.copy()
    if point is None:
        return img
    x, y = round(point[0]), round(point[1])
    cv2.circle(img, (x, y), 14, (0, 0, 255), 2)
    h, w = img.shape[:2]
    x0, y0 = max(min(x - HALF, w - 2 * HALF), 0), max(min(y - HALF, h - 2 * HALF), 0)
    crop = frame[y0 : y0 + 2 * HALF, x0 : x0 + 2 * HALF]
    zoom = cv2.resize(crop, None, fx=ZOOM, fy=ZOOM, interpolation=cv2.INTER_CUBIC)
    cv2.rectangle(zoom, (0, 0), (zoom.shape[1] - 1, zoom.shape[0] - 1), (0, 0, 255), 2)
    cx, cy = (x - x0) * ZOOM, (y - y0) * ZOOM
    cv2.drawMarker(zoom, (cx, cy), (0, 0, 255), cv2.MARKER_CROSS, 16, 1)
    img[0 : zoom.shape[0], 0 : zoom.shape[1]] = zoom
    return img


def run_ball(
    match_dir: Path,
    video: VideoSource,
    fps: float,
    homography: Homography,
    start_s: float,
    seconds: float,
    label: str,
    tracker: BallTracker | None = None,
    progress: Callable[[int, int], None] | None = None,
) -> BallStats:
    frames, fps = read_segment(video, start_s, seconds, fps)
    obs = (tracker or ClassicalBallTracker()).track(frames, progress)
    net_y = float(homography.to_image([(5.0, 10.0)])[0][1])
    stats = summarise(obs, len(frames), net_y)
    out = match_dir / BALL_DIR
    out.mkdir(exist_ok=True)
    (out / f"{label}.json").write_text(
        json.dumps(
            {
                "start_s": start_s,
                "fps": fps,
                "stats": asdict(stats),
                "track": [asdict(o) for o in obs],
            }
        ),
        encoding="utf-8",
    )
    rng = np.random.default_rng(7)
    seen = [o for o in obs if o.seen]
    with_ball = sorted(rng.choice(len(seen), min(SAMPLES_WITH_BALL, len(seen)), replace=False))
    tracked = {o.frame for o in obs}
    empty = [i for i in range(1, len(frames) - 1) if i not in tracked]
    without = sorted(rng.choice(len(empty), min(SAMPLES_WITHOUT_BALL, len(empty)), replace=False))
    rows: list[list[str]] = []
    picks: list[tuple[int, tuple[float, float] | None]] = [
        (seen[i].frame, (seen[i].x, seen[i].y)) for i in with_ball
    ] + [(empty[i], None) for i in without]
    picks = [picks[i] for i in rng.permutation(len(picks))]
    for n, (f, pt) in enumerate(picks, 1):
        name = f"{label}_{n:02d}.jpg"
        cv2.imwrite(str(out / name), sample_frame(frames[f], pt))
        rows.append([name, "círculo rojo" if pt else "sin círculo", "", ""])
    with (out / f"{label}_hoja.csv").open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh, delimiter=";")
        writer.writerow(
            ["Imagen", "Qué hay", "¿Se ve la bola? (SI/NO)", "¿Círculo en la bola? (SI/NO)"]
        )
        writer.writerows(rows)
    return stats
