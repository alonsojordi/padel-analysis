from pathlib import Path

import pytest
from typer.testing import CliRunner

from padel import __version__
from padel.cli import app

runner = CliRunner()


def test_help_lists_commands() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "version" in result.output


def test_version() -> None:
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert __version__ in result.output


def test_config_check_ok(tmp_path: Path) -> None:
    cfg = tmp_path / "padel.toml"
    (tmp_path / "v").mkdir()
    cfg.write_text(
        '[paths]\nvideos_dir = "v"\nwork_dir = "w"\nmodels_dir = "m"\n', encoding="utf-8"
    )
    result = runner.invoke(app, ["config", "check", "--config", str(cfg)])
    assert result.exit_code == 0, result.output
    assert "paths.work_dir" in result.output
    assert "paths.videos_dir" not in result.output


def test_config_check_missing_file(tmp_path: Path) -> None:
    result = runner.invoke(app, ["config", "check", "--config", str(tmp_path / "padel.toml")])
    assert result.exit_code == 1


def test_models_list_empty_registry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("padel.cli.REGISTRY", ())
    result = runner.invoke(app, ["models", "list"])
    assert result.exit_code == 0
    assert "vacío" in result.output


def test_models_download_unknown_name() -> None:
    result = runner.invoke(app, ["models", "download", "no-existe"])
    assert result.exit_code == 1
