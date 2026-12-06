import hashlib
import io
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO

import pytest
from pydantic import ValidationError

from padel.models.download import DownloadError, download, is_installed, model_path
from padel.models.registry import REGISTRY, ModelSpec, get_model

PAYLOAD = b"fake-onnx-weights" * 1000


def _spec(**overrides: str) -> ModelSpec:
    fields = {
        "name": "fake-detector",
        "version": "1.0",
        "filename": "fake.onnx",
        "url": "https://example.invalid/fake.onnx",
        "sha256": hashlib.sha256(PAYLOAD).hexdigest(),
        "licence": "Apache-2.0",
        "source": "https://example.invalid/repo",
        "purpose": "tests",
    }
    fields.update(overrides)
    return ModelSpec(**fields)  # type: ignore[arg-type]


class FakeOpener:
    """Serves bytes from memory: tests never touch the network."""

    def __init__(self, payload: bytes, fail: bool = False) -> None:
        self.payload = payload
        self.fail = fail
        self.calls: list[str] = []

    @contextmanager
    def __call__(self, url: str, timeout: float) -> Iterator[BinaryIO]:
        self.calls.append(url)
        if self.fail:
            raise ConnectionResetError("boom")
        yield io.BytesIO(self.payload)


def test_registry_entries_are_valid_and_unique() -> None:
    names = [spec.name for spec in REGISTRY]
    assert len(names) == len(set(names))
    for spec in REGISTRY:
        ModelSpec.model_validate(spec.model_dump())


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("licence", "AGPL-3.0"),
        ("licence", "PML-1.0"),
        ("licence", "CC-BY-NC-4.0"),
        ("url", "http://example.invalid/x.onnx"),
        ("sha256", "abc"),
        ("filename", "../evil.onnx"),
        ("name", "Bad Name"),
    ],
)
def test_spec_rejects_invalid(field: str, value: str) -> None:
    with pytest.raises(ValidationError):
        _spec(**{field: value})


def test_get_model() -> None:
    spec = _spec()
    assert get_model("fake-detector", (spec,)) is spec
    with pytest.raises(KeyError):
        get_model("missing", (spec,))


def test_download_verifies_and_installs(tmp_path: Path) -> None:
    spec = _spec()
    opener = FakeOpener(PAYLOAD)

    path = download(spec, tmp_path, opener=opener)

    assert path == model_path(spec, tmp_path)
    assert path.read_bytes() == PAYLOAD
    assert is_installed(spec, tmp_path)
    assert not list(tmp_path.rglob("*.part"))


def test_download_skips_when_already_verified(tmp_path: Path) -> None:
    spec = _spec()
    download(spec, tmp_path, opener=FakeOpener(PAYLOAD))
    opener = FakeOpener(PAYLOAD)
    download(spec, tmp_path, opener=opener)
    assert opener.calls == []
    download(spec, tmp_path, opener=opener, force=True)
    assert len(opener.calls) == 1


def test_download_rejects_wrong_hash(tmp_path: Path) -> None:
    spec = _spec()
    with pytest.raises(DownloadError, match="SHA-256"):
        download(spec, tmp_path, opener=FakeOpener(b"tampered"))
    assert not model_path(spec, tmp_path).exists()
    assert not list(tmp_path.rglob("*.part"))


def test_download_replaces_corrupted_file(tmp_path: Path) -> None:
    spec = _spec()
    target = model_path(spec, tmp_path)
    target.parent.mkdir(parents=True)
    target.write_bytes(b"corrupted")
    assert not is_installed(spec, tmp_path)
    download(spec, tmp_path, opener=FakeOpener(PAYLOAD))
    assert is_installed(spec, tmp_path)


def test_network_error_leaves_no_partial_file(tmp_path: Path) -> None:
    spec = _spec()
    with pytest.raises(DownloadError) as exc:
        download(spec, tmp_path, opener=FakeOpener(PAYLOAD, fail=True))
    assert str(tmp_path) not in str(exc.value)
    assert not list(tmp_path.rglob("*.part"))


def test_default_opener_refuses_plain_http(tmp_path: Path) -> None:
    spec = _spec().model_copy(update={"url": "http://example.invalid/x"})
    with pytest.raises(DownloadError, match="https"):
        download(spec, tmp_path)
