from pathlib import Path

from padel.points.segment import Point
from padel.video.clips import clip_command, clip_name, clip_window


def test_window_adds_margins_and_stays_inside_video() -> None:
    assert clip_window(Point(10.0, 20.0, 0.9, 1.0), 100.0) == (8.0, 13.5)
    start, length = clip_window(Point(0.5, 99.5, 0.9, 1.0), 100.0)
    assert start == 0.0 and length == 100.0


def test_name_and_command() -> None:
    assert clip_name(3) == "punto-03.mp4"
    cmd = clip_command("ffmpeg", Path("p.mp4"), Path("o.mp4"), 8.0, 13.5)
    assert cmd[cmd.index("-ss") + 1] == "8.000" and "-an" in cmd and cmd[-1] == "o.mp4"


def test_command_can_convert_the_original() -> None:
    cmd = clip_command("ffmpeg", Path("v.mov"), Path("o.mp4"), 1.0, 2.0, "scale=1280:720")
    assert cmd[cmd.index("-vf") + 1] == "scale=1280:720"
    assert "-vf" not in clip_command("ffmpeg", Path("p.mp4"), Path("o.mp4"), 1.0, 2.0)
