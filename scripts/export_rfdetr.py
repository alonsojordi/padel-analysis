"""Export RF-DETR (Apache-2.0 sizes only) to ONNX, once, outside the app.

Needs ``rfdetr`` (Apache-2.0) and PyTorch in a SEPARATE environment, never in the project one:

    uv venv C:\\padel\\export-venv
    uv pip install --python C:\\padel\\export-venv "rfdetr[onnx]"
    C:\\padel\\export-venv\\Scripts\\python scripts\\export_rfdetr.py C:\\padel\\models

The weights are downloaded by the ``rfdetr`` package itself (this is an explicit, manual step).
"""

from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

SIZES = {"nano": "RFDETRNano", "small": "RFDETRSmall"}  # Apache-2.0; XL/2XL are PML 1.0


def main(models_dir: Path) -> None:
    import rfdetr  # type: ignore[import-not-found,unused-ignore]

    models_dir.mkdir(parents=True, exist_ok=True)
    for size, class_name in SIZES.items():
        with tempfile.TemporaryDirectory() as tmp:
            model = getattr(rfdetr, class_name)()
            model.export(output_dir=tmp)
            produced = sorted(Path(tmp).glob("*.onnx"))
            if not produced:
                raise SystemExit(f"{size}: no se generó ningún .onnx")
            target = models_dir / f"rfdetr-{size}.onnx"
            shutil.copy2(produced[0], target)
            print(f"{size}: {target}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("uso: export_rfdetr.py CARPETA_DE_MODELOS")
    main(Path(sys.argv[1]))
