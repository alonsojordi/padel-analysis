from pathlib import Path

import pytest

from padel.video import review_clip as rc
from padel.video.clips import ClipError


def test_window_names_and_command() -> None:
    assert rc.window_name(4.0, 36.5) == "v_0000040_0000365.mp4"
    cmd = rc.review_command("ffmpeg", Path("a.mov"), Path("o.mp4"), 4.0, 32.5, None)
    assert "-an" not in cmd and "aac" in cmd and "0:a:0?" in cmd  # keeps the sound


def test_cut_window_clamps_and_caches(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    class Done:
        returncode = 0
        stderr = ""

    def fake_run(cmd: list[str], **kw: object) -> Done:
        calls.append(cmd)
        Path(cmd[-1]).write_bytes(b"x")
        return Done()

    monkeypatch.setattr(rc.subprocess, "run", fake_run)
    monkeypatch.setattr(rc, "require_tool", lambda n: "ffmpeg")
    name, a, b = rc.cut_window(tmp_path, Path("v.mov"), -5.0, 9999.0, 100.0, None)
    assert (a, b) == (0.0, 100.0) and (tmp_path / rc.REVIEW_CLIPS_DIR / name).is_file()
    rc.cut_window(tmp_path, Path("v.mov"), -5.0, 9999.0, 100.0, None)
    assert len(calls) == 1  # cached
    _, a, b = rc.cut_window(tmp_path, Path("v.mov"), 0.0, 500.0, 1000.0, None)
    assert b - a == rc.MAX_WINDOW_S
    with pytest.raises(ClipError):
        rc.cut_window(tmp_path, Path("v.mov"), 5.0, 5.4, 100.0, None)


def test_old_clips_are_pruned(tmp_path: Path) -> None:
    folder = tmp_path / rc.REVIEW_CLIPS_DIR
    folder.mkdir()
    for k in range(rc.KEEP_CLIPS + 5):
        (folder / f"v_{k:07d}_0000000.mp4").write_bytes(b"x")
    rc._prune(folder)
    assert len(list(folder.glob("v_*.mp4"))) == rc.KEEP_CLIPS
