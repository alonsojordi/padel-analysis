import json
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest

from padel.core.match import MATCH_FILE, default_name, ingest, load_match
from padel.video.probe import ProbeError, parse_probe, probe
from padel.video.proxy import PARTS_DIR, ProxySettings, chunk_command, video_filter

IPHONE_HDR = {
    "streams": [
        {
            "codec_type": "video",
            "codec_name": "hevc",
            "width": 1920,
            "height": 1080,
            "avg_frame_rate": "60846/1014",
            "r_frame_rate": "60/1",
            "duration": "1014.6",
            "nb_frames": "60846",
            "pix_fmt": "yuv420p10le",
            "color_transfer": "arib-std-b67",
            "tags": {"creation_time": "2026-12-06T10:40:58.000000Z"},
        },
        {"codec_type": "audio", "codec_name": "aac"},
    ],
    "format": {"duration": "1014.6", "tags": {"location": "+41.0+002.0/"}},
}


def test_parse_iphone_hdr() -> None:
    meta = parse_probe(IPHONE_HDR)
    assert meta.is_hdr
    assert meta.fps == pytest.approx(60.0059, rel=1e-3)
    assert meta.frame_count == 60846
    assert meta.rotation_deg == 0
    assert meta.created_at == datetime(2026, 12, 6, 10, 40, 58, tzinfo=UTC)
    assert "location" not in meta.model_dump_json()


def test_parse_rotation_and_sdr() -> None:
    data = json.loads(json.dumps(IPHONE_HDR))
    stream = data["streams"][0]
    stream["side_data_list"] = [{"rotation": -90}]
    stream["color_transfer"] = "bt709"
    meta = parse_probe(data)
    assert meta.rotation_deg == 270
    assert meta.display_size == (1080, 1920)
    assert not meta.is_hdr


def test_parse_rejects_audio_only() -> None:
    with pytest.raises(ProbeError):
        parse_probe({"streams": [{"codec_type": "audio"}], "format": {}})


def test_default_name_is_local_date_and_time(tmp_path: Path) -> None:
    meta = parse_probe(IPHONE_HDR)
    expected = meta.created_at.astimezone().strftime("%Y-%m-%d_%H%M")  # type: ignore[union-attr]
    assert default_name(meta, tmp_path) == expected
    assert len(expected) == len("2026-12-06_1140")


def test_filter_tonemaps_only_hdr() -> None:
    hdr = parse_probe(IPHONE_HDR)
    settings = ProxySettings()
    assert "tonemap" in video_filter(hdr, settings, zscale=True)
    assert "tonemap" not in video_filter(hdr, settings, zscale=False)
    assert video_filter(hdr, settings, zscale=True).endswith("scale=-2:720:flags=bicubic")


def test_chunk_command_strips_audio_and_metadata(tmp_path: Path) -> None:
    meta = parse_probe(IPHONE_HDR)
    cmd = chunk_command(
        "ffmpeg", tmp_path / "in.mov", tmp_path / "out.mp4", meta, ProxySettings(), 120, 60,
        zscale=True,
    )  # fmt: skip
    joined = " ".join(cmd)
    assert "-an" in cmd
    assert "-map_metadata -1" in joined
    assert "-frames:v 60" in joined
    assert "-ss 2.000000" in joined
    assert "-r 60" in joined


needs_ffmpeg = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="FFmpeg not installed",
)


def _synthetic_video(path: Path, seconds: int = 5, *, hdr: bool = False) -> None:
    """Generated test pattern: no real footage involved."""
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", f"testsrc2=size=640x360:rate=30:duration={seconds}",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-metadata", "creation_time=2026-12-06T10:40:58Z",
    ]  # fmt: skip
    if hdr:
        cmd += ["-color_primaries", "bt2020", "-color_trc", "arib-std-b67",
                "-colorspace", "bt2020nc"]  # fmt: skip
    subprocess.run([*cmd, str(path)], check=True)


@needs_ffmpeg
@pytest.mark.parametrize("hdr", [False, True])
def test_ingest_end_to_end(tmp_path: Path, hdr: bool) -> None:
    src = tmp_path / "videos" / "clip.mp4"
    src.parent.mkdir()
    _synthetic_video(src, hdr=hdr)
    work = tmp_path / "work"
    calls: list[tuple[int, int]] = []

    info, created = ingest(
        src,
        work,
        settings=ProxySettings(chunk_seconds=2),
        progress=lambda d, t: calls.append((d, t)),
        make_copy=True,
    )

    assert created
    assert calls[-1] == (150, 150)  # progress counts frames
    assert [d for d, _ in calls] == sorted(d for d, _ in calls)
    match_dir = work / info.name
    assert (match_dir / MATCH_FILE).is_file()
    assert not (match_dir / PARTS_DIR).exists()
    assert info.proxy is not None
    proxy = probe(match_dir / info.proxy.file)
    assert proxy.frame_count == 150
    assert proxy.height == 360  # never upscaled
    assert proxy.created_at is None  # metadata stripped
    assert load_match(match_dir) == info

    again, created_again = ingest(
        src, work, settings=ProxySettings(chunk_seconds=2), make_copy=True
    )
    assert not created_again
    assert again.name == info.name


@needs_ffmpeg
def test_ingest_resumes_finished_chunks(tmp_path: Path) -> None:
    src = tmp_path / "clip.mp4"
    _synthetic_video(src, seconds=4)
    work = tmp_path / "work"
    settings = ProxySettings(chunk_seconds=2)
    info, _ = ingest(src, work, settings=settings, make_copy=True)
    match_dir = work / info.name
    assert info.proxy is not None
    (match_dir / info.proxy.file).unlink()

    # Simulate an interruption after the first chunk: keep a marker chunk in place.
    meta = probe(src)
    parts = match_dir / PARTS_DIR / settings.digest(meta)
    parts.mkdir(parents=True)
    _synthetic_video(parts / "00000.mp4", seconds=2)
    marker_mtime = (parts / "00000.mp4").stat().st_mtime

    calls: list[int] = []
    ingest(src, work, settings=settings, progress=lambda d, t: calls.append(d), make_copy=True)
    assert calls[0] == 60  # first chunk reused instantly, not re-encoded
    assert calls[-1] == 120
    assert (match_dir / info.proxy.file).is_file()
    assert marker_mtime > 0


@needs_ffmpeg
def test_ingest_without_copy_only_registers(tmp_path: Path) -> None:
    src = tmp_path / "clip.mp4"
    _synthetic_video(src, seconds=2)
    work = tmp_path / "work"
    info, created = ingest(src, work)
    assert created and info.proxy is None
    assert info.source_path == str(src.resolve())
    assert not (work / info.name / "proxy.mp4").exists()
    assert ingest(src, work)[1] is False
