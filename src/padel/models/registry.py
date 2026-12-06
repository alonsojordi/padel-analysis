"""Registry of model weights.

Every weight is pinned by URL and SHA-256 and carries its licence. Only licences allowed by
CLAUDE.md are accepted. Add the same entry to ``THIRD_PARTY.md`` after checking the licence
in the official source. The first weights are added after the detector benchmark (T-04).
"""

from __future__ import annotations

import re
from typing import Final

from pydantic import BaseModel, ConfigDict, Field, field_validator

ALLOWED_LICENCES: Final = frozenset(
    {"MIT", "BSD-2-Clause", "BSD-3-Clause", "Apache-2.0", "ISC", "PSF-2.0", "CC-BY-4.0"}
)

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_SAFE_FILENAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class ModelSpec(BaseModel):
    """A downloadable model weight file."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    version: str
    filename: str
    url: str
    sha256: str
    licence: str
    source: str
    purpose: str

    @field_validator("url", "source")
    @classmethod
    def _https_only(cls, value: str) -> str:
        if not value.startswith("https://"):
            raise ValueError("must be an https:// URL")
        return value

    @field_validator("sha256")
    @classmethod
    def _valid_sha256(cls, value: str) -> str:
        value = value.lower()
        if not _SHA256.match(value):
            raise ValueError("must be 64 hexadecimal characters")
        return value

    @field_validator("filename")
    @classmethod
    def _safe_filename(cls, value: str) -> str:
        if not _SAFE_FILENAME.match(value) or ".." in value:
            raise ValueError("must be a plain file name")
        return value

    @field_validator("licence")
    @classmethod
    def _allowed_licence(cls, value: str) -> str:
        if value not in ALLOWED_LICENCES:
            raise ValueError(f"licence {value!r} is not allowed (see CLAUDE.md)")
        return value


REGISTRY: Final[tuple[ModelSpec, ...]] = (
    ModelSpec(
        name="yolox-s",
        version="0.1.1rc0",
        filename="yolox-s.onnx",
        url="https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_s.onnx",
        sha256="c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063",
        licence="Apache-2.0",
        source="https://github.com/Megvii-BaseDetection/YOLOX",
        purpose="Detector de personas (candidato del banco de pruebas, 640 px)",
    ),
    ModelSpec(
        name="yolox-tiny",
        version="0.1.1rc0",
        filename="yolox-tiny.onnx",
        url="https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_tiny.onnx",
        sha256="427cc366d34e27ff7a03e2899b5e3671425c262ea2291f88bb942bc1cc70b0f7",
        licence="Apache-2.0",
        source="https://github.com/Megvii-BaseDetection/YOLOX",
        purpose="Detector de personas (candidato del banco de pruebas, 416 px)",
    ),
)


def get_model(name: str, registry: tuple[ModelSpec, ...] = REGISTRY) -> ModelSpec:
    """Look up a model by name."""
    for spec in registry:
        if spec.name == name:
            return spec
    raise KeyError(name)
