"""Compare identity methods, including a simulation of partners dressed alike (dev tool)."""

from __future__ import annotations

import itertools
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from padel.court.homography import Homography
from padel.players.appearance import Look, mean_look
from padel.players.continuity import assign_by_continuity
from padel.players.identity import PLAYER_IDS, TrackResult
from padel.players.track_stage import prepare_timeline
from padel.players.tracklets import (
    assign_identities,
    build_tracklets,
    frames_from_owner,
    refine_models,
)

COLOUR_WEIGHT = 0.5


@dataclass(frozen=True)
class Agreement:
    same: float  # of the samples where the reference sees a player, same person and same label
    covered: float  # of those, fraction where the method also labels someone
    best_relabel: float  # same, after the best renaming of J1-J4 (labels are arbitrary)


def _seen(result: TrackResult) -> dict[tuple[float, str], tuple[float, float]]:
    return {
        (f.t, p.player_id): (p.x, p.y)
        for f in result.frames
        for p in f.players
        if p.state == "seen" and p.x is not None and p.y is not None
    }


def agreement(reference: TrackResult, test: TrackResult) -> Agreement:
    ref, got = _seen(reference), _seen(test)
    if not ref:
        return Agreement(0.0, 0.0, 0.0)
    by_time: dict[float, dict[str, tuple[float, float]]] = {}
    for (t, pid), xy in got.items():
        by_time.setdefault(t, {})[pid] = xy
    same = covered = 0
    for (t, pid), xy in ref.items():
        mine = by_time.get(t, {}).get(pid)
        if mine is not None:
            covered += 1
            same += mine == xy
    best = 0
    for perm in itertools.permutations(PLAYER_IDS):
        rename = dict(zip(PLAYER_IDS, perm, strict=True))
        hits = sum(1 for (t, pid), xy in ref.items() if by_time.get(t, {}).get(rename[pid]) == xy)
        best = max(best, hits)
    n = len(ref)
    return Agreement(same / n, covered / n, best / n)


def alike(models: dict[str, Look]) -> dict[str, Look]:
    """Colour models as if partners (J1-J2 and J3-J4) wore exactly the same clothes."""
    out = dict(models)
    for a, b in (("J1", "J2"), ("J3", "J4")):
        mixed = mean_look([models[a], models[b]])
        out[a] = out[b] = mixed
    return out


def compare(
    match_dir: Path,
    homography: Homography,
    say: Callable[[str], None] = lambda _: None,
) -> dict[str, Agreement]:
    t0 = time.monotonic()

    def lap(what: str) -> None:
        say(f"  [{time.monotonic() - t0:5.0f} s] {what}")

    timeline, models = prepare_timeline(match_dir, homography)
    lap(f"detecciones cargadas ({len(timeline)} muestras)")
    if not models:
        return {}
    tracklets = build_tracklets(timeline)
    lap(f"{len(tracklets)} tramos de persona")
    refined = refine_models(tracklets, models)
    lap("colores refinados")
    reference = frames_from_owner(
        timeline, tracklets, assign_identities(tracklets, refined), refined
    )
    out: dict[str, Agreement] = {}

    simple = refine_models(tracklets, alike(models))
    lap("colores con ropa igual refinados")
    owner = assign_identities(tracklets, simple)
    out["colour, partners dressed alike"] = agreement(
        reference, frames_from_owner(timeline, tracklets, owner, simple)
    )
    lap("método actual con ropa igual")
    owner = assign_by_continuity(tracklets, None, 0.0)
    lap("continuidad calculada")
    out["continuity only"] = agreement(
        reference, frames_from_owner(timeline, tracklets, owner, None)
    )
    owner = assign_by_continuity(tracklets, refined, COLOUR_WEIGHT)
    out["continuity + colour"] = agreement(
        reference, frames_from_owner(timeline, tracklets, owner, refined)
    )
    owner = assign_by_continuity(tracklets, alike(refined), COLOUR_WEIGHT)
    out["continuity + colour, partners dressed alike"] = agreement(
        reference, frames_from_owner(timeline, tracklets, owner, refined)
    )
    return out
