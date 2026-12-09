"""T-80 to T-82: timings, play windows from hits and frames read straight from a video."""

from __future__ import annotations

import json
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest

from padel.core.timing import Timings, maybe
from padel.points.windows import covered, play_windows, windows_digest
from padel.video.frames import OriginalVideo, analysis_size, clip_filter, pipe_filter
from padel.video.probe import VideoMeta, probe
from padel.vision.detector import Detection, HybridDetector, backend_name, detect_tiled


def meta(hdr: bool, width: int = 1920, height: int = 1080, rotation: int = 0) -> VideoMeta:
    return VideoMeta(
        duration_s=60.0,
        width=width,
        height=height,
        fps=59.97,
        frame_count=None,
        codec="hevc",
        pix_fmt="yuv420p10le" if hdr else "yuv420p",
        color_transfer="arib-std-b67" if hdr else None,
        rotation_deg=rotation,
        created_at=datetime(2026, 12, 6, tzinfo=UTC),
    )


def test_timings_accumulate_and_save(tmp_path: Path) -> None:
    t = Timings()
    with t.measure("a"):
        pass
    t.add("b", 3.0, calls=2)
    t.add("b", 3.0)
    with maybe(None, "nothing"):
        pass
    summary = t.summary(video_minutes=2.0)
    assert summary["b"]["s"] == 6.0 and summary["b"]["llamadas"] == 3
    assert summary["b"]["min_por_min"] == 0.05
    path = t.save(tmp_path / "perfil.json", 2.0, {"fps": 5})
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["fps"] == 5 and list(data["partes"]) == ["a", "b"]


def test_play_windows_skip_long_silences() -> None:
    rally1 = np.arange(100.0, 110.0, 1.0)
    rally2 = np.arange(130.0, 140.0, 1.5)  # 20 s later: same stretch
    after_break = np.arange(300.0, 312.0, 1.0)  # 160 s later: a break, skipped
    stray = np.array([500.0, 502.0])  # two sounds are not a rally
    noise = np.arange(550.0, 650.0, 2.0)  # 100 s of steady sounds: not a rally either
    hits = np.concatenate((after_break, rally1, stray, rally2, noise))
    windows = play_windows(hits, duration=700.0)
    assert windows == [(90.0, 149.0), (290.0, 321.0)]
    assert covered(windows, 700.0) == pytest.approx((59 + 31) / 700)
    assert play_windows(np.arange(1.0, 6.0), duration=8.0) == [(0.0, 8.0)]
    assert play_windows(np.zeros(0), 100.0) == []
    assert windows_digest(windows) != windows_digest(windows[:1])


def test_pipe_filter_drops_and_scales_before_tonemap() -> None:
    hdr = pipe_filter(meta(True), 5, 720, zscale=True)
    assert hdr.index("fps=5") < hdr.index("scale=1280:720") < hdr.index("tonemap")
    assert hdr.endswith("format=bgr24")
    assert "tonemap" not in pipe_filter(meta(False), 5, 720, zscale=True)
    assert "fps=" not in pipe_filter(meta(False), None, 720, zscale=True)
    assert clip_filter(meta(True), zscale=True).endswith("format=yuv420p")


def test_analysis_size_matches_the_old_copy() -> None:
    assert analysis_size(meta(False)) == (1280, 720)
    assert analysis_size(meta(False, 640, 360)) == (640, 360)  # never upscaled
    assert analysis_size(meta(False, 1920, 1080, rotation=90)) == (404, 720)  # width kept even


class _Fixed:
    """Finds one person in the middle of whatever it is given; records the crop widths."""

    def __init__(self) -> None:
        self.widths: list[int] = []

    def detect(self, frame: np.ndarray) -> list[Detection]:  # type: ignore[type-arg]
        self.widths.append(frame.shape[1])
        h, w = frame.shape[:2]
        return [Detection(x1=w / 2 - 5, y1=h / 2 - 20, x2=w / 2 + 5, y2=h / 2, score=0.9)]


def test_hybrid_sends_the_first_tile_to_the_graphics() -> None:
    graphics, cpu = _Fixed(), _Fixed()
    hybrid = HybridDetector(graphics, cpu)
    frame = np.zeros((100, 400, 3), dtype=np.uint8)
    found = detect_tiled(hybrid, frame, (0, 0, 400, 100))
    assert len(graphics.widths) == 1 and len(cpu.widths) == 1
    plain = detect_tiled(_Fixed(), frame, (0, 0, 400, 100))
    assert sorted(d.x1 for d in found) == sorted(d.x1 for d in plain)
    assert backend_name(hybrid) == "grafica+cpu" and backend_name(cpu) == "cpu"


needs_ffmpeg = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="FFmpeg not installed",
)


@needs_ffmpeg
def test_original_video_reads_sampled_frames(tmp_path: Path) -> None:
    src = tmp_path / "clip.mp4"
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=6",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(src),
    ]  # fmt: skip
    subprocess.run(cmd, check=True)
    video = OriginalVideo(src, probe(src))
    assert video.size == (640, 360)
    frames = list(video.window(2.0, 2.0, 5))
    assert len(frames) == 10
    assert [round(t, 2) for t, _ in frames[:3]] == [2.0, 2.2, 2.4]
    assert frames[0][1].shape == (360, 640, 3)
    one = video.frame_at(3.0)
    assert one is not None and one.shape == (360, 640, 3)
    # Stopping early must not raise or leave FFmpeg running.
    first = next(iter(video.window(0.0, 6.0, 30)))
    assert first[0] == 0.0
    assert len(video.digest()) == 16


def test_smoothing_window_is_in_seconds() -> None:
    from padel.metrics.positions import WINDOW_FAR_S, WINDOW_NEAR_S, odd_window

    assert (odd_window(WINDOW_NEAR_S, 0.1), odd_window(WINDOW_FAR_S, 0.1)) == (5, 9)  # as in v0
    assert (odd_window(WINDOW_NEAR_S, 0.2), odd_window(WINDOW_FAR_S, 0.2)) == (3, 5)
    assert odd_window(0.1, 1.0) == 1


def test_no_openvino_tool_that_can_send_usage_data() -> None:
    """Only OpenVINO's runtime is used; its conversion tools (the telemetry part) never are."""
    src = Path(__file__).resolve().parents[1] / "src"
    text = "\n".join(p.read_text(encoding="utf-8") for p in src.rglob("*.py"))
    for banned in ("openvino.tools", "convert_model", "openvino_telemetry"):
        assert banned not in text
