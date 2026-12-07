from padel.metrics.physical import MatchMetrics, PairMetrics, PlayerMetrics
from padel.points.segment import Point
from padel.report.insights import key_points, pair_notes, player_notes


def _p(pid: str, dist: float, net: float, back: float, far: bool = False) -> PlayerMetrics:
    return PlayerMetrics(pid, 600.0, dist, 1.5, 5.0, 3, net, 100.0 - net - back, back, far)


def test_player_notes_relative() -> None:
    group = [
        _p("J1", 1500, 40, 20),
        _p("J2", 1000, 5, 80),
        _p("J3", 900, 20, 50),
        _p("J4", 800, 20, 50),
    ]
    first = player_notes(group[0], group)
    assert any("más metros" in t for t in first.strengths)
    assert any("red" in t for t in first.strengths)
    second = player_notes(group[1], group)
    assert any("fondo" in t for t in second.weaknesses)
    assert any("poco a la red" in t for t in second.weaknesses)


def test_pair_notes() -> None:
    assert pair_notes(PairMetrics(("J1", "J2"), 3.0, 80.0, False)).strengths
    assert len(pair_notes(PairMetrics(("J1", "J2"), 7.0, 30.0, False)).weaknesses) == 2


def test_key_points_max_three() -> None:
    m = MatchMetrics(
        players=[_p("J1", 1, 1, 1), _p("J2", 2, 1, 1), _p("J3", 3, 1, 1)],
        pairs=[
            PairMetrics(("J1", "J2"), 3.0, 80.0, False),
            PairMetrics(("J3", "J4"), 3.0, 80.0, False),
        ],
    )
    lines = key_points(m, [Point(0.0, 10.0, 0.9, 1.0)])
    assert len(lines) == 3 and "1 punto" in lines[0]


def test_precision_warning_is_not_a_weakness_and_neutral_fallback() -> None:
    group = [_p("J1", 1500, 40, 20), _p("J2", 1000, 20, 50), _p("J3", 900, 20, 50, True)]
    notes = player_notes(group[2], group)
    assert not any("precis" in t for t in notes.weaknesses)
    assert notes.strengths and "Reparto equilibrado" in notes.strengths[0]
