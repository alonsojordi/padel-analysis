"""Fine-tune TrackNetV3 (MIT, code and checkpoints) on the user's own ball labels, on CPU.

Runs in the SEPARATE PyTorch environment (never in the project one), like
``export_tracknet.py``. The upstream code is only imported from a local clone; none of it is
copied here. Labels come from ``padel bola-marcar`` (``ball_labels.csv``) and stay on the
computer: nothing is uploaded anywhere.

    C:\\padel\\export-venv-tn\\Scripts\\python scripts\\finetune_tracknet.py ^
        --clone C:\\padel\\third_party\\TrackNetV3 ^
        --ckpt C:\\padel\\third_party\\TrackNetV3\\ckpts\\TrackNet_best.pt ^
        --salida C:\\padel\\work\\bola-ajuste ^
        --partido C:\\padel\\videos\\VIDEO.MOV C:\\padel\\work\\PARTIDO\\ball_labels.csv ^
        [--horas 3] [--prueba]

Several ``--partido VIDEO LABELS`` pairs can be given. Stops by itself after ``--horas`` and
saves ``TrackNet_ft.pt`` (same format as upstream, so ``export_tracknet.py`` converts it) after
every epoch and when time runs out. Resumable: re-run the same command.
Batch 2 with all threads is what fits in 8 GB of RAM (see ADR 0009).
"""

from __future__ import annotations

import argparse
import bisect
import csv
import itertools
import random
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

CLIP_SECONDS = 3.0
SEQ_TOLERANCE_S = 0.034  # a frame takes the label of the nearest mark within this time
HOLDOUT_FRACTION = 0.15  # clips kept apart to measure progress
HIT_RADIUS_PX = 4.0  # in the 512x288 picture (same as upstream's tolerance)


@dataclass(frozen=True)
class Mark:
    t: float
    x: float
    y: float
    visible: bool


def read_marks(path: Path) -> list[Mark]:
    with path.open(encoding="utf-8", newline="") as fh:
        return [
            Mark(float(r["t"]), float(r["x"]), float(r["y"]), r["visible"] == "1")
            for r in csv.DictReader(fh)
        ]


def interpolate(marks: list[Mark], step: float, max_gap: float = 0.2) -> list[Mark]:
    """Linear fill between two close visible marks (same rule as padel.ball.labeling)."""
    ordered = sorted(marks, key=lambda m: m.t)
    out = list(ordered)
    for a, b in itertools.pairwise(ordered):
        if not (a.visible and b.visible) or not (0 < b.t - a.t <= max_gap):
            continue
        t = a.t + step
        while t < b.t - step / 2:
            f = (t - a.t) / (b.t - a.t)
            out.append(Mark(t, a.x + f * (b.x - a.x), a.y + f * (b.y - a.y), True))
            t += step
    return sorted(out, key=lambda m: m.t)


def label_for(times: list[float], marks: list[Mark], t: float) -> Mark | None:
    k = bisect.bisect_left(times, t)
    best: Mark | None = None
    for j in (k - 1, k):
        near = 0 <= j < len(marks) and abs(marks[j].t - t) <= SEQ_TOLERANCE_S
        if near and (best is None or abs(marks[j].t - t) < abs(best.t - t)):
            best = marks[j]
    return best


def clip_starts(marks: list[Mark]) -> list[float]:
    """Start of every labelled 3 s clip (marks are saved per clip, 15 per second)."""
    seen: dict[float, int] = {}
    for m in marks:
        key = round(m.t // 1.0)  # coarse bucket, used only to group
        seen[key] = seen.get(key, 0) + 1
    return sorted({float(k) for k, n in seen.items() if n >= 8})


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--clone", type=Path, required=True)
    ap.add_argument("--ckpt", type=Path, required=True)
    ap.add_argument("--salida", type=Path, required=True)
    ap.add_argument(
        "--partido", nargs=2, action="append", metavar=("VIDEO", "LABELS"), required=True
    )
    ap.add_argument("--horas", type=float, default=3.0)
    ap.add_argument("--epocas", type=int, default=5)
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument(
        "--congelar",
        type=float,
        default=0.6,
        help="fraction of the weights (from the input side) that stay frozen (0 = train all)",
    )
    ap.add_argument("--hilos", type=int, default=8)
    ap.add_argument("--prueba", action="store_true", help="a few steps, to check it all works")
    args = ap.parse_args()

    sys.path.insert(0, str(args.clone))
    import cv2
    import numpy as np
    import torch  # type: ignore[import-not-found,unused-ignore]
    from utils.general import HEIGHT, WIDTH, get_model  # type: ignore[import-not-found]

    torch.set_num_threads(args.hilos)
    random.seed(13)
    torch.manual_seed(13)
    ckpt = torch.load(args.ckpt, map_location="cpu")
    seq_len = int(ckpt["param_dict"]["seq_len"])
    bg_mode = str(ckpt["param_dict"]["bg_mode"])
    if bg_mode not in ("", "concat"):
        raise SystemExit(f"Modo de fondo no admitido: {bg_mode!r}")
    model = get_model("TrackNet", seq_len, bg_mode)
    model.load_state_dict(ckpt["model"])
    args.salida.mkdir(parents=True, exist_ok=True)
    out_path = args.salida / "TrackNet_ft.pt"
    if out_path.is_file():
        resume = torch.load(out_path, map_location="cpu")
        model.load_state_dict(resume["model"])
        done_epochs = int(resume.get("epoch", 0))
        print(f"Reanudo desde la época {done_epochs}.")
    else:
        done_epochs = 0

    # Freeze the input side (generic features), train the rest.
    params = list(model.parameters())
    n_frozen = int(len(params) * max(0.0, min(args.congelar, 1.0)))
    for p in params[:n_frozen]:
        p.requires_grad = False
    trainable = [p for p in params if p.requires_grad]
    print(f"Pesos congelados: {n_frozen} de {len(params)} tensores.")
    optim = torch.optim.Adam(trainable, lr=args.lr)

    def prepare(frame: np.ndarray) -> np.ndarray:  # BGR frame -> 3xHxW float 0-255
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        res = cv2.resize(rgb, (WIDTH, HEIGHT), interpolation=cv2.INTER_CUBIC)
        return np.moveaxis(res, -1, 0).astype(np.float32)

    def heatmap(m: Mark | None) -> np.ndarray:
        h = np.zeros((HEIGHT, WIDTH), np.float32)
        if m is not None and m.visible:
            cv2.circle(h, (round(m.x * WIDTH), round(m.y * HEIGHT)), 3, 1.0, -1)
        return h

    # Samples: (video path, background, frames, targets, points)
    train_set: list[tuple[np.ndarray, np.ndarray, list[Mark | None]]] = []
    hold_set: list[tuple[np.ndarray, np.ndarray, list[Mark | None]]] = []
    for video, labels_file in args.partido:
        cap = cv2.VideoCapture(video)
        fps = cap.get(cv2.CAP_PROP_FPS) or 60.0
        marks = interpolate(read_marks(Path(labels_file)), 1.0 / fps)
        times = [m.t for m in marks]
        starts = clip_starts(marks)
        print(f"{Path(video).name}: {len(starts)} segundos con marcas, {fps:.0f} fps")
        # background: median of frames sampled across the labelled clips
        bg_frames = []
        for s in starts[:: max(len(starts) // 40, 1)]:
            cap.set(cv2.CAP_PROP_POS_FRAMES, round(s * fps))
            ok, fr = cap.read()
            if ok:
                bg_frames.append(fr)
        if not bg_frames:
            continue
        median = np.median(np.stack(bg_frames), axis=0).astype(np.uint8)
        background = prepare(median)
        rng = random.Random(7)  # noqa: S311
        by_second = {round(s): s for s in starts}
        seconds = sorted(by_second)
        hold = {s for s in seconds if rng.random() < HOLDOUT_FRACTION}
        for s in seconds:
            cap.set(cv2.CAP_PROP_POS_FRAMES, round(s * fps))
            frames, stamps = [], []
            for k in range(round(1.0 * fps)):
                ok, fr = cap.read()
                if not ok:
                    break
                frames.append(prepare(fr))
                stamps.append(s + k / fps)
            for i in range(0, len(frames) - seq_len + 1, seq_len):
                labs = [label_for(times, marks, t) for t in stamps[i : i + seq_len]]
                if any(lab is None for lab in labs):
                    continue
                x = np.stack(frames[i : i + seq_len])
                item = (x.astype(np.uint8), background.astype(np.uint8), labs)
                (hold_set if s in hold else train_set).append(item)
        cap.release()
    print(f"Secuencias: {len(train_set)} para entrenar, {len(hold_set)} para comprobar.")
    if not train_set:
        raise SystemExit("No hay secuencias completas con marcas.")

    def batch_of(
        items: list[tuple[Any, Any, list[Mark | None]]],
    ) -> tuple[torch.Tensor, torch.Tensor]:
        xs, ys = [], []
        for frames, bg, labs in items:
            chans = ([bg.astype(np.float32)] if bg_mode == "concat" else []) + [
                f.astype(np.float32) for f in frames
            ]
            xs.append(np.concatenate(chans, axis=0) / 255.0)
            ys.append(np.stack([heatmap(m) for m in labs]))
        return torch.from_numpy(np.stack(xs)), torch.from_numpy(np.stack(ys))

    def loss_fn(pred: torch.Tensor, y: torch.Tensor) -> torch.Tensor:
        # Weighted binary cross-entropy of TrackNetV2 (focuses on the few ball pixels).
        p = pred.clamp(1e-7, 1 - 1e-7)
        return -((1 - p) ** 2 * y * torch.log(p) + p**2 * (1 - y) * torch.log(1 - p)).mean()

    def evaluate() -> tuple[float, float]:
        model.eval()
        tp = fp = fn = 0
        with torch.no_grad():
            for i in range(0, len(hold_set), 2):
                chunk = hold_set[i : i + 2]
                x, _ = batch_of(chunk)
                heat = model(x).numpy()
                for b, (_, _, labs) in enumerate(chunk):
                    for k, lab in enumerate(labs):
                        mask = (heat[b, k] > 0.5).astype(np.uint8)
                        n, _, stats, cents = cv2.connectedComponentsWithStats(mask)
                        found = None
                        if n > 1:
                            j = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
                            found = (cents[j][0], cents[j][1])
                        if lab is not None and lab.visible:
                            if found is None:
                                fn += 1
                            elif (
                                np.hypot(found[0] - lab.x * WIDTH, found[1] - lab.y * HEIGHT)
                                <= HIT_RADIUS_PX
                            ):
                                tp += 1
                            else:
                                fp += 1
                                fn += 1
                        elif found is not None:
                            fp += 1
        model.train()
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        return precision, recall

    def save(epoch: int) -> None:
        torch.save(
            {"epoch": epoch, "model": model.state_dict(), "param_dict": ckpt["param_dict"]},
            out_path,
        )

    deadline = time.time() + args.horas * 3600
    if hold_set:
        p0, r0 = evaluate()
        print(
            f"Antes de entrenar: precisión {p0:.0%}, recall {r0:.0%} "
            f"(en {len(hold_set)} secuencias)"
        )
    model.train()
    steps_done = 0
    for epoch in range(done_epochs + 1, args.epocas + 1):
        order = list(range(len(train_set)))
        random.shuffle(order)
        total = 0.0
        for count, i in enumerate(range(0, len(order) - 1, 2), start=1):
            x, y = batch_of([train_set[j] for j in order[i : i + 2]])
            optim.zero_grad()
            loss = loss_fn(model(x), y)
            loss.backward()
            optim.step()
            total += float(loss.detach())
            steps_done += 1
            if count % 25 == 0:
                left = (
                    (len(order) // 2 - count)
                    * (time.time() - (deadline - args.horas * 3600))
                    / max(steps_done, 1)
                )
                print(
                    f"Época {epoch}: paso {count}/{len(order) // 2}, pérdida {total / count:.5f}, "
                    f"faltan ≈{left / 60:.0f} min",
                    flush=True,
                )
            if args.prueba and count >= 3:
                print(f"Prueba correcta: 3 pasos, pérdida {total / count:.5f}.")
                return
            if time.time() > deadline:
                save(epoch - 1)
                print("Tiempo agotado: guardado lo avanzado (sin contar la época a medias).")
                return
        save(epoch)
        if hold_set:
            p, r = evaluate()
            print(f"Época {epoch} terminada: precisión {p:.0%}, recall {r:.0%}.", flush=True)
    print(f"Listo: {out_path}")


if __name__ == "__main__":
    main()
