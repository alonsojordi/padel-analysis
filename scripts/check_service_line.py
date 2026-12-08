"""Check tracked positions against a painted line (dev tool, outputs stay in the work folder).

Takes moments when a near-court player is tracked within 0.25 m of the near service line
(y = 3.05 m) and saves a frame with the projected line (yellow) and the tracked foot position
(red cross), so a person can see whether the feet really touch the line.

Usage: uv run python scripts/check_service_line.py MATCH [--n 12] [--lado cerca|lejos]
(``lejos`` uses the far service line, y = 16.95 m, and the far-court players.)
"""

from __future__ import annotations

import argparse

import cv2
import numpy as np

from padel.config import load_settings
from padel.court.calibration import load_calibration
from padel.metrics.positions import load_positions
from padel.video.proxy import PROXY_NAME

SERVICE_Y_NEAR = 3.05
SERVICE_Y_FAR = 16.95
BAND_M = 0.25
MIN_GAP_S = 25.0


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("match")
    parser.add_argument("--n", type=int, default=12)
    parser.add_argument("--lado", choices=("cerca", "lejos"), default="cerca")
    args = parser.parse_args()
    settings = load_settings()
    match_dir = settings.paths.work_dir / args.match
    calibration = load_calibration(match_dir)
    pos = load_positions(match_dir)
    if calibration is None or pos is None:
        raise SystemExit("Faltan calibración o métricas del partido.")
    hom = calibration.homography
    service_y = SERVICE_Y_NEAR if args.lado == "cerca" else SERVICE_Y_FAR
    picks: list[tuple[float, int]] = []
    for i, t in enumerate(pos.t):
        if not pos.play[i]:
            continue
        for p in range(4):
            if abs(pos.y[p, i] - service_y) <= BAND_M and 0.5 < pos.x[p, i] < 9.5:
                if all(abs(t - t0) >= MIN_GAP_S for t0, _ in picks):
                    picks.append((float(t), p))
                break
    rng = np.random.default_rng(3)
    if len(picks) > args.n:
        picks = [picks[i] for i in sorted(rng.choice(len(picks), args.n, replace=False))]
    out = match_dir / ("linea_saque" if args.lado == "cerca" else "linea_saque_lejos")
    out.mkdir(exist_ok=True)
    cap = cv2.VideoCapture(str(match_dir / PROXY_NAME))
    fps = cap.get(cv2.CAP_PROP_FPS) or 60.0
    line = hom.to_image([(0.0, service_y), (10.0, service_y)]).astype(int)
    for n, (t, p) in enumerate(picks, 1):
        cap.set(cv2.CAP_PROP_POS_FRAMES, round(t * fps))
        ok, frame = cap.read()
        if not ok:
            continue
        cv2.line(frame, tuple(line[0]), tuple(line[1]), (0, 255, 255), 1)
        i = int(np.searchsorted(pos.t, t))
        u, v = hom.to_image([(pos.x[p, i], pos.y[p, i])])[0]
        cv2.drawMarker(frame, (int(u), int(v)), (0, 0, 255), cv2.MARKER_CROSS, 18, 2)
        cv2.imwrite(str(out / f"{args.match}_{n:02d}.jpg"), frame)
    cap.release()
    print(f"{len(picks)} imágenes en {out}")


if __name__ == "__main__":
    main()
