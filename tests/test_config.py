from pathlib import Path

import pytest

from padel.config import ConfigError, load_settings, missing_dirs, parse_settings

VALID = """
[paths]
videos_dir = "{v}"
work_dir = "{w}"
models_dir = "{m}"

[processing]
player_fps = 5
"""


def _write(tmp: Path, text: str) -> Path:
    cfg = tmp / "padel.toml"
    cfg.write_text(text, encoding="utf-8")
    return cfg


def _dirs(base: Path) -> dict[str, str]:
    return {k: (base / k).as_posix() for k in ("v", "w", "m")}


def test_loads_valid_config_outside_repo(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    data_root = tmp_path / "padel"
    cfg = _write(repo, VALID.format(**_dirs(data_root)))

    settings = load_settings(cfg, repo_root=repo)

    assert settings.processing.player_fps == 5
    assert settings.processing.chunk_seconds == 60  # default
    assert settings.paths.work_dir == (data_root / "w").resolve()
    assert settings.court.width == 10.0


def test_rejects_folders_inside_repo(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    cfg = _write(
        repo,
        VALID.format(v=(tmp_path / "out").as_posix(), w="work", m=(repo / "models").as_posix()),
    )

    with pytest.raises(ConfigError) as exc:
        load_settings(cfg, repo_root=repo)

    msg = str(exc.value)
    assert "paths.work_dir" in msg
    assert "paths.models_dir" in msg
    assert "paths.videos_dir" not in msg
    assert str(tmp_path) not in msg  # no full paths in error messages


def test_relative_paths_resolve_against_config_dir(tmp_path: Path) -> None:
    settings = parse_settings(
        {"paths": {"videos_dir": "v", "work_dir": "../w", "models_dir": "m"}},
        base_dir=tmp_path / "cfg",
        repo_root=None,
    )
    assert settings.paths.work_dir == (tmp_path / "w").resolve()


@pytest.mark.parametrize(
    ("section", "values"),
    [
        ("processing", {"player_fps": 0}),
        ("processing", {"detector_input": 650}),
        ("processing", {"unknown_key": 1}),
        ("court", {"width": -1}),
    ],
)
def test_rejects_invalid_values(tmp_path: Path, section: str, values: dict[str, object]) -> None:
    data: dict[str, object] = {
        "paths": {"videos_dir": "v", "work_dir": "w", "models_dir": "m"},
        section: values,
    }
    with pytest.raises(ConfigError, match=section):
        parse_settings(data, base_dir=tmp_path, repo_root=None)


def test_missing_paths_section(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="paths"):
        parse_settings({}, base_dir=tmp_path, repo_root=None)


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match=r"padel\.toml"):
        load_settings(tmp_path / "padel.toml", repo_root=None)


def test_invalid_toml(tmp_path: Path) -> None:
    cfg = _write(tmp_path, "[paths\n")
    with pytest.raises(ConfigError, match="TOML"):
        load_settings(cfg, repo_root=None)


def test_env_var_selects_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = _write(tmp_path, VALID.format(**_dirs(tmp_path / "data")))
    monkeypatch.setenv("PADEL_CONFIG", str(cfg))
    monkeypatch.chdir(tmp_path)
    assert load_settings(repo_root=None).processing.player_fps == 5


def test_missing_dirs(tmp_path: Path) -> None:
    (tmp_path / "v").mkdir()
    settings = parse_settings(
        {"paths": {"videos_dir": "v", "work_dir": "w", "models_dir": "m"}},
        base_dir=tmp_path,
        repo_root=None,
    )
    assert missing_dirs(settings) == ["work_dir", "models_dir"]


def test_example_config_is_valid(tmp_path: Path) -> None:
    example = Path(__file__).resolve().parents[1] / "padel.toml.example"
    cfg = _write(tmp_path, example.read_text(encoding="utf-8"))
    settings = load_settings(cfg, repo_root=None)
    assert settings.processing.detector_input == 640
