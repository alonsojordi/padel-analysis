from padel.metrics.physical import MatchMetrics, PairMetrics, PlayerMetrics, SideMetrics
from padel.report.advice import EX_NET, pair_advice, player_advice


def _side(net: float, mid: float, back: float) -> SideMetrics:
    return SideMetrics(100, 100, 1.0, 3.0, net, mid, back, False)


def _p(pid: str, dist: float, net: float, mid: float, back: float) -> PlayerMetrics:
    return PlayerMetrics(
        pid, 600.0, dist, 1.0, 3.0, 1, net, mid, back, False, _side(net, mid, back), None
    )


def _match(dists: list[float], par: float, gap: float) -> MatchMetrics:
    ps = [
        _p("J1", dists[0], 3, 37, 60),
        _p("J2", dists[1], 8, 49, 43),
        _p("J3", dists[2], 9, 50, 41),
        _p("J4", dists[3], 9, 38, 53),
    ]
    return MatchMetrics(
        ps,
        [PairMetrics(("J1", "J2"), gap, par, False), PairMetrics(("J3", "J4"), gap, 40.0, False)],
    )


def test_player_with_back_game_gets_the_net_exercise() -> None:
    a, b = _match([540, 700, 660, 630], 38, 5.4), _match([550, 670, 720, 590], 49, 5.1)
    adv = player_advice(0, a, b, b)
    assert any("al fondo" in t for t in adv.weaknesses)
    assert EX_NET in adv.exercises and len(adv.exercises) <= 2


def test_effort_changes_between_sets() -> None:
    a, b = _match([540, 700, 660, 630], 38, 5.4), _match([550, 670, 720, 590], 49, 5.1)
    assert any("Sube de ritmo" in t for t in player_advice(2, a, b, b).strengths)
    assert any("Baja el ritmo" in t for t in player_advice(3, a, b, b).weaknesses)


def test_pair_coordination_and_net() -> None:
    a, b = _match([540, 700, 660, 630], 38, 5.4), _match([550, 670, 720, 590], 49, 5.1)
    adv = pair_advice(0, a, b, b, str)
    assert any("coordinación" in t for t in adv.strengths)
    assert any("ceden la red" in t for t in adv.weaknesses)
