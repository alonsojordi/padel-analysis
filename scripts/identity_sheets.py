"""One contact sheet per identity (dev tool, outputs stay in the work folder).

For J1-J4 takes evenly spaced moments where that identity was seen and tiles the crops, so a
person can check whether each sheet always shows the same player (clothes, side, team).

Usage: uv run python scripts/identity_sheets.py MATCH [--n 12]
"""

from __future__ import annotations

import argparse

import cv2
import numpy as np

from padel.config import load_settings
from padel.core.match import load_match
from padel.players.identity import PLAYER_IDS
from padel.players.track_stage import load_tracks

CROP_H = 220


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("match")
    parser.add_argument("--n", type=int, default=12)
    args = parser.parse_args()
    settings = load_settings()
    match_dir = settings.paths.work_dir / args.match
    info = load_match(match_dir)
    tracks = load_tracks(match_dir)
    if info is None or tracks is None:
        raise SystemExit("Faltan la importación o el seguimiento del partido.")
    cap = cv2.VideoCapture(str(match_dir / info.proxy.file))
    fps = info.proxy.fps
    out = match_dir / "identidad_fichas"
    out.mkdir(exist_ok=True)
    for pid in PLAYER_IDS:
        seen = [
            (f.t, p.box)
            for f in tracks.result.frames
            for p in f.players
            if p.player_id == pid and p.state == "seen" and p.box is not None
        ]
        if not seen:
            continue
        picks = [seen[int(i)] for i in np.linspace(0, len(seen) - 1, args.n)]
        tiles = []
        for t, box in picks:
            cap.set(cv2.CAP_PROP_POS_FRAMES, round(t * fps))
            ok, frame = cap.read()
            if not ok:
                continue
            x1, y1, x2, y2 = box
            bw, bh = x2 - x1, y2 - y1
            x1, x2 = max(int(x1 - 0.3 * bw), 0), min(int(x2 + 0.3 * bw), frame.shape[1])
            y1, y2 = max(int(y1 - 0.1 * bh), 0), min(int(y2 + 0.1 * bh), frame.shape[0])
            crop = frame[y1:y2, x1:x2]
            if crop.size == 0:
                continue
            scale = CROP_H / crop.shape[0]
            crop = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
            crop = cv2.copyMakeBorder(
                crop, 0, 0, 0, max(70 - crop.shape[1], 0), cv2.BORDER_CONSTANT
            )
            label = f"{int(t // 60)}:{int(t % 60):02d}"
            cv2.putText(crop, label, (4, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2)
            tiles.append(crop)
        if tiles:
            rows = [tiles[i : i + 6] for i in range(0, len(tiles), 6)]
            width = max(sum(t.shape[1] for t in r) for r in rows)
            canvas = [
                cv2.copyMakeBorder(
                    np.hstack(r), 0, 0, 0, width - sum(t.shape[1] for t in r), cv2.BORDER_CONSTANT
                )
                for r in rows
            ]
            cv2.imwrite(str(out / f"{pid}.jpg"), np.vstack(canvas))
    cap.release()
    print(f"Fichas en {out}")


if __name__ == "__main__":
    main()
