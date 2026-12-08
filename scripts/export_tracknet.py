"""Export TrackNetV3 (MIT, code and checkpoints) to ONNX, once, outside the app.

Needs PyTorch (BSD) in a SEPARATE environment, never in the project one, and a local clone of
https://github.com/qaz812345/TrackNetV3 with its ``TrackNet_best.pt`` checkpoint. The upstream
code is only imported from the clone; none of it is copied into this repository.

    uv venv C:\\padel\\export-venv-tn
    uv pip install --python C:\\padel\\export-venv-tn torch numpy ^
        --index-url https://download.pytorch.org/whl/cpu
    uv pip install --python C:\\padel\\export-venv-tn opencv-python-headless pillow pandas ^
        parse onnx onnxscript
    C:\\padel\\export-venv-tn\\Scripts\\python scripts\\export_tracknet.py ^
        CLONE CKPT C:\\padel\\models

Writes ``tracknet-v3.onnx`` and ``tracknet-v3.json`` (sequence length, background mode, size).
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path


def main(clone: Path, ckpt_path: Path, models_dir: Path) -> None:
    sys.path.insert(0, str(clone))
    import torch  # type: ignore[import-not-found,unused-ignore]
    from utils.general import HEIGHT, WIDTH, get_model  # type: ignore[import-not-found,unused-ignore]

    ckpt = torch.load(ckpt_path, map_location="cpu")
    seq_len = int(ckpt["param_dict"]["seq_len"])
    bg_mode = str(ckpt["param_dict"]["bg_mode"])
    model = get_model("TrackNet", seq_len, bg_mode)
    model.load_state_dict(ckpt["model"])
    model.eval()
    channels = {"": 3 * seq_len, "subtract": seq_len, "subtract_concat": 4 * seq_len}.get(
        bg_mode, 3 * (seq_len + 1)
    )
    dummy = torch.zeros(1, channels, HEIGHT, WIDTH)
    models_dir.mkdir(parents=True, exist_ok=True)
    target = models_dir / "tracknet-v3.onnx"
    torch.onnx.export(
        model,
        dummy,
        str(target),
        input_names=["frames"],
        output_names=["heatmaps"],
        opset_version=17,
        dynamic_axes={"frames": {0: "batch"}, "heatmaps": {0: "batch"}},
        dynamo=False,
    )
    sha = hashlib.sha256(target.read_bytes()).hexdigest()
    info = {
        "seq_len": seq_len,
        "bg_mode": bg_mode,
        "width": WIDTH,
        "height": HEIGHT,
        "channels": channels,
        "sha256": sha,
        "ckpt_sha256": hashlib.sha256(ckpt_path.read_bytes()).hexdigest(),
    }
    (models_dir / "tracknet-v3.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    print(json.dumps(info))


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit("uso: export_tracknet.py CLON CHECKPOINT CARPETA_DE_MODELOS")
    main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
