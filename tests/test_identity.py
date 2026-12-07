"""Identity tracking on synthetic trajectories (no real video)."""

from __future__ import annotations

import math

from padel.players.identity import (
    Candidate,
    best_assignment,
    initial_assignment,
    merge_duplicates,
    track_players,
)

DT = 0.2  # 5 fps


def cand(x: float, y: float, score: float = 0.9) -> Candidate:
    return Candidate(x=x, y=y, score=score, box=(x, y, x + 1, y + 2))


START = {"J1": (2.5, 4.0), "J2": (7.5, 4.0), "J3": (2.5, 16.0), "J4": (7.5, 16.0)}


def moving(pid: str, t: float) -> tuple[float, float]:
    """Smooth wandering around the start position, at most ~2 m/s."""
    x0, y0 = START[pid]
    phase = {"J1": 0.0, "J2": 1.0, "J3": 2.0, "J4": 3.0}[pid]
    return x0 + 1.5 * math.sin(0.7 * t + phase), y0 + 1.5 * math.cos(0.5 * t + phase)


def test_initial_assignment_by_half_and_side() -> None:
    cands = [cand(8, 3), cand(2, 5), cand(7, 15), cand(3, 17)]
    got = initial_assignment(cands)
    assert got is not None
    assert got["J1"].x == 2 and got["J2"].x == 8
    assert got["J3"].x == 3 and got["J4"].x == 7


def test_initial_assignment_needs_two_per_half() -> None:
    assert initial_assignment([cand(2, 3), cand(8, 3), cand(5, 4), cand(3, 15)]) is None


def test_merge_duplicates_keeps_best_score() -> None:
    merged = merge_duplicates([cand(5, 5, 0.6), cand(5.3, 5.1, 0.9), cand(8, 8, 0.5)])
    assert len(merged) == 2
    assert merged[0].score == 0.9


def test_best_assignment_gates_and_prefers_cheap() -> None:
    costs = [[0.2, 5.0], [4.0, 0.3]]
    assert best_assignment(costs, [1.2, 1.2]) == [0, 1]
    # nothing within the gate: both unmatched
    assert best_assignment([[5.0], [6.0]], [1.2, 1.2]) == [None, None]


def test_tracks_four_players_with_noise_missing_detections_and_spectator() -> None:
    samples = []
    for k in range(200):
        t = k * DT
        cands = [cand(*moving(pid, t)) for pid in START]
        if k % 7 == 3:
            cands.pop(2)  # a missed detection
        cands.append(cand(12.0, 9.0, 0.6))  # a spectator inside the mask margin
        samples.append((t, cands))
    result = track_players(samples)
    assert result.identity_breaks == []
    wrong = 0
    for frame, (t, _) in zip(result.frames, samples, strict=True):
        for p in frame.players:
            if p.state == "seen":
                ex, ey = moving(p.player_id, t)
                if math.hypot(p.x - ex, p.y - ey) > 0.5:  # type: ignore[operator]
                    wrong += 1
    assert wrong == 0


def test_crossing_players_are_marked_doubtful() -> None:
    samples = []
    for k in range(30):
        t = k * DT
        a = 2.5 + 5.0 * (k / 29)  # J1 walks right
        b = 7.5 - 5.0 * (k / 29)  # J2 walks left: they cross in the middle
        cands = [cand(a, 4.0), cand(b, 4.4), cand(2.5, 16), cand(7.5, 16)]
        samples.append((t, cands))
    result = track_players(samples)
    assert any(p.doubtful for f in result.frames for p in f.players if p.player_id in ("J1", "J2"))


LOOKS = {
    pid: tuple(1.0 if k % 21 == n else 0.0 for k in range(42))
    for n, pid in enumerate(("J1", "J2", "J3", "J4"))
}


def look_cand(x: float, y: float, pid: str) -> Candidate:
    return Candidate(x=x, y=y, score=0.9, box=(x, y, x + 1, y + 2), look=LOOKS[pid])


def test_colour_keeps_identities_when_partners_cross() -> None:
    samples = []
    for k in range(40):
        t = k * DT
        a = 2.5 + 5.0 * (k / 39)  # J1 walks right
        b = 7.5 - 5.0 * (k / 39)  # J2 walks left, passing through J1
        cands = [
            look_cand(a, 4.0, "J1"),
            look_cand(b, 4.2, "J2"),
            look_cand(2.5, 16, "J3"),
            look_cand(7.5, 16, "J4"),
        ]
        samples.append((t, cands))
    result = track_players(samples)
    last = {p.player_id: p for p in result.frames[-1].players}
    assert last["J1"].x is not None and last["J1"].x > 6.5  # J1 ended on the right
    assert last["J2"].x is not None and last["J2"].x < 3.5


def test_identities_survive_a_pause_and_a_change_of_sides() -> None:
    samples = []
    for k in range(40):
        samples.append((k * DT, [look_cand(*START[p], p) for p in START]))
    for k in range(40, 120):  # play stops: nobody on court for 16 s
        samples.append((k * DT, []))
    swapped = {"J1": START["J3"], "J2": START["J4"], "J3": START["J1"], "J4": START["J2"]}
    for k in range(120, 130):  # teams have changed sides
        samples.append((k * DT, [look_cand(*swapped[p], p) for p in START]))
    result = track_players(samples)
    last = {p.player_id: p for p in result.frames[-1].players}
    assert all(p.state == "seen" for p in last.values())
    assert last["J1"].y is not None and last["J1"].y > 10  # J1 now on the far side
    assert last["J3"].y is not None and last["J3"].y < 10


def test_continuity_keeps_partners_apart_without_colour() -> None:
    import math

    from padel.players.continuity import assign_by_continuity
    from padel.players.identity import Candidate
    from padel.players.tracklets import build_tracklets

    def cand(x: float, y: float) -> Candidate:
        return Candidate(x=x, y=y, score=0.9, box=(0.0, 0.0, 10.0, 20.0), look=None)

    # Near team J1 (left) and J2 (right); far team J3, J4. Everyone sways a little.
    samples = []
    for k in range(120):
        t = k * 0.2
        w = math.sin(t / 3)
        samples.append(
            (
                t,
                [
                    cand(2.5 + w, 4.0),
                    cand(7.5 - w, 4.5),
                    cand(2.5 - w, 15.0),
                    cand(7.5 + w, 15.5),
                ],
            )
        )
    owner = assign_by_continuity(build_tracklets(samples), None, 0.0)
    labels = {k: pid for k, pid in owner.items()}
    assert sorted(labels.values()) == ["J1", "J2", "J3", "J4"]


def test_continuity_is_fast_with_many_spurious_tracklets() -> None:
    import time

    from padel.players.continuity import assign_by_continuity
    from padel.players.identity import Candidate
    from padel.players.tracklets import build_tracklets

    def cand(x: float, y: float) -> Candidate:
        return Candidate(x=x, y=y, score=0.9, box=(0.0, 0.0, 10.0, 20.0), look=None)

    samples = []
    for k in range(200):
        t = k * 0.2
        people = [cand(2.5, 4.0), cand(7.5, 4.5), cand(2.5, 15.0), cand(7.5, 15.5)]
        if k >= 100:  # a crowd of short-lived detections appears at once
            people += [cand(0.5 + 0.7 * i, 1.0 + (k % 3)) for i in range(12)]
        samples.append((t, people))
    start = time.monotonic()
    owner = assign_by_continuity(build_tracklets(samples), None, 0.0)
    assert time.monotonic() - start < 5.0
    assert set(owner.values()) <= {"J1", "J2", "J3", "J4"}
