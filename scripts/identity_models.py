"""Print the colour model of each identity in plain words (dev tool).

Usage: uv run python scripts/identity_models.py MATCH
"""

from __future__ import annotations

import argparse
from itertools import combinations

from padel.config import load_settings
from padel.court.calibration import load_calibration
from padel.players.appearance import HUE_BINS, PART_SIZE, VALUE_BINS, distance
from padel.players.track_stage import prepare_timeline


def describe(part: tuple[float, ...]) -> str:
    hues = part[:HUE_BINS]
    bright = part[HUE_BINS : HUE_BINS + VALUE_BINS]
    top = sorted(range(HUE_BINS), key=lambda i: -hues[i])[:2]
    shown = ", ".join(f"tono {i * 10}-{i * 10 + 9}º {hues[i]:.0%}" for i in top if hues[i] > 0.05)
    levels = " ".join(f"{v:.0%}" for v in bright)
    return f"brillo (negro a blanco) {levels}" + (f", {shown}" if shown else "")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("match")
    args = parser.parse_args()
    settings = load_settings()
    match_dir = settings.paths.work_dir / args.match
    calibration = load_calibration(match_dir)
    if calibration is None:
        raise SystemExit("Falta la calibración.")
    _, models = prepare_timeline(match_dir, calibration.homography)
    if not models:
        raise SystemExit("No hay modelos de color.")
    for pid, look in sorted(models.items()):
        print(f"{pid}: torso: {describe(look[:PART_SIZE])}")
        print(f"    piernas: {describe(look[PART_SIZE:])}")
    for a, b in combinations(sorted(models), 2):
        print(f"distancia {a}-{b}: {distance(models[a], models[b]):.2f}")


if __name__ == "__main__":
    main()
