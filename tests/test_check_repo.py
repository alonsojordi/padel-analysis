import importlib.util
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_repo.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_repo", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_repo"] = module
    spec.loader.exec_module(module)
    return module


check_repo = _load()


@pytest.mark.parametrize(
    ("path", "reason"),
    [
        ("videos/IMG_0001.MOV", "vídeo"),
        ("a/b/clip.mp4", "vídeo"),
        ("frame.PNG", "imagen"),
        ("src/padel/report/logo.jpg", "imagen"),
        ("out/positions.parquet", "datos"),
        ("weights/rfdetr.onnx", "peso"),
        ("model.safetensors", "peso"),
        ("padel.toml", "padel.toml"),
        ("sub/padel.toml", "padel.toml"),
    ],
)
def test_forbidden(path: str, reason: str) -> None:
    violations = check_repo.check_entry(path, 10)
    assert violations, path
    assert reason in violations[0].reason


@pytest.mark.parametrize(
    "path",
    [
        "docs/img/esquema.png",
        "padel.toml.example",
        "src/padel/models/registry.py",
        "README.md",
        "uv.lock",
    ],
)
def test_allowed(path: str) -> None:
    assert check_repo.check_entry(path, 1000) == []


def test_size_limit() -> None:
    assert check_repo.check_entry("data.csv", check_repo.MAX_BYTES) == []
    (v,) = check_repo.check_entry("data.csv", check_repo.MAX_BYTES + 1)
    assert "5 MB" in v.reason


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def test_checks_git_index(tmp_path: Path) -> None:
    _git(tmp_path, "init", "-q")
    (tmp_path / "ok.py").write_text("print('ok')\n", encoding="utf-8")
    (tmp_path / "big.csv").write_bytes(b"0" * (check_repo.MAX_BYTES + 1))
    (tmp_path / "clip.mov").write_bytes(b"fake")
    (tmp_path / "untracked.mp4").write_bytes(b"fake")  # not staged: ignored
    _git(tmp_path, "add", "ok.py", "big.csv", "clip.mov")

    entries = check_repo.index_entries(tmp_path)
    assert sorted(p for p, _ in entries) == ["big.csv", "clip.mov", "ok.py"]
    bad = {v.path for v in check_repo.check_entries(entries)}
    assert bad == {"big.csv", "clip.mov"}


def test_main_exit_codes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _git(tmp_path, "init", "-q")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "ok.py").write_text("x = 1\n", encoding="utf-8")
    _git(tmp_path, "add", "ok.py")
    assert check_repo.main([]) == 0
    (tmp_path / "w.onnx").write_bytes(b"fake")
    _git(tmp_path, "add", "w.onnx")
    assert check_repo.main([]) == 1


def test_this_repository_is_clean() -> None:
    repo = SCRIPT.parents[1]
    if not (repo / ".git").exists():
        pytest.skip("not a git checkout")
    assert check_repo.check_entries(check_repo.index_entries(repo)) == []
