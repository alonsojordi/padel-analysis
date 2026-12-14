"""Who is who for the web: pictures, answers, skipping and redoing (synthetic data only)."""

from pathlib import Path

import numpy as np
import pytest

from padel.players import who
from padel.players.anchors import ANCHOR_DIR, load_anchors
from padel.players.identity import Frame, PlayerState, TrackResult
from padel.players.track_stage import Segment, Tracks


def _frame(t: float) -> Frame:
    xs = {"J1": 1.0, "J2": 4.0, "J3": 6.0, "J4": 9.0}
    players = [
        PlayerState(
            player_id=pid,
            state="seen",
            x=x,
            y=5.0 + (0 if pid in ("J1", "J2") else 10),
            box=(x * 100, 0.0, x * 100 + 50, 120.0),
        )
        for pid, x in xs.items()
    ]
    return Frame(t=t, players=players)


class BlankVideo:
    size = (1280, 720)
    duration = 100.0

    def digest(self) -> str:
        return "x"

    def frame_at(self, t: float) -> np.ndarray:  # type: ignore[type-arg]
        return np.zeros((720, 1280, 3), dtype=np.uint8)


@pytest.fixture
def tracks() -> Tracks:
    frames = [_frame(float(t)) for t in range(10, 90)]
    segment = Segment(start=10.0, end=90.0, seen_fraction=1.0, doubtful_fraction=0.0)
    return Tracks(result=TrackResult(frames=frames, identity_breaks=[]), segments=[segment])


def test_prepare_writes_numbered_pictures(tmp_path: Path, tracks: Tracks) -> None:
    n = who.prepare(tmp_path, tracks, BlankVideo(), start=0.0)  # type: ignore[arg-type]
    assert n == who.WHO_COUNT
    assert len(list((tmp_path / ANCHOR_DIR).glob("quien_*.jpg"))) == n
    assert len(who.load_images(tmp_path)) == n
    assert not who.is_confirmed(tmp_path)


def test_save_confirmation_stores_anchors(tmp_path: Path, tracks: Tracks) -> None:
    who.prepare(tmp_path, tracks, BlankVideo(), start=0.0)  # type: ignore[arg-type]
    good = ["J1", "J2", "J3", "J4"]
    answers: list[list[str] | None] = [good, good, ["J2", "J1", "J4", "J3"], None, None, None]
    assert who.save_confirmation(tmp_path, tracks, answers) == 3
    anchors = load_anchors(tmp_path)
    assert len(anchors) == 3 and who.is_confirmed(tmp_path)
    # box number 1 is the leftmost person: with the answer J2 J1 ... it is J2
    assert anchors[2].players[0].player_id == "J2"


def test_answers_are_validated(tmp_path: Path, tracks: Tracks) -> None:
    who.prepare(tmp_path, tracks, BlankVideo(), start=0.0)  # type: ignore[arg-type]
    good = ["J1", "J2", "J3", "J4"]
    for bad in (
        "no",
        [good] * 5,  # wrong length
        [good, good, None, None, None, None],  # fewer than 3 confirmed
        [good, good, good, ["J1", "J1", "J3", "J4"], None, None],  # repeated J
        [good, good, good, ["J1", "J2", "J3"], None, None],  # missing number
    ):
        with pytest.raises(who.WhoError):
            who.save_confirmation(tmp_path, tracks, bad)
    assert not who.is_confirmed(tmp_path)


def test_pictures_that_no_longer_match_are_refused(tmp_path: Path, tracks: Tracks) -> None:
    who.prepare(tmp_path, tracks, BlankVideo(), start=0.0)  # type: ignore[arg-type]
    other = Tracks(result=TrackResult(frames=[_frame(500.0)], identity_breaks=[]), segments=[])
    good = ["J1", "J2", "J3", "J4"]
    with pytest.raises(who.WhoError):
        who.save_confirmation(tmp_path, other, [good] * 6)


def test_skip_and_reset(tmp_path: Path, tracks: Tracks) -> None:
    who.skip(tmp_path)
    assert who.is_confirmed(tmp_path)
    who.prepare(tmp_path, tracks, BlankVideo(), start=0.0)  # type: ignore[arg-type]
    good = ["J1", "J2", "J3", "J4"]
    who.save_confirmation(tmp_path, tracks, [good] * 6)
    assert not (tmp_path / who.SKIP_FILE).exists()  # confirming replaces "skip"
    who.reset(tmp_path)
    assert not who.is_confirmed(tmp_path)
    assert not list((tmp_path / ANCHOR_DIR).glob("quien_*.jpg"))
    assert who.load_images(tmp_path) == []
