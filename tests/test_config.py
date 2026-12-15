from pathlib import Path

from scribefold.config import AppConfig, load_config, save_config
from scribefold.core import DEFAULT_MAX_CHARS


def test_load_missing_config_returns_defaults(tmp_path: Path) -> None:
    cfg, warn = load_config(tmp_path / "missing.json")
    assert warn is None
    assert cfg.last_project_dir == ""
    assert cfg.max_chars == DEFAULT_MAX_CHARS
    assert cfg.onboarding_shown is False


def test_save_and_load_config_roundtrip(tmp_path: Path) -> None:
    cfg_file = tmp_path / "Scribefold" / "config.json"
    original = AppConfig(
        last_project_dir="D:/projects/demo",
        last_output_dir="D:/out/demo",
        max_chars=80_000,
        ignore_dirs=[".git", "dist"],
        onboarding_shown=True,
    )
    save_config(original, cfg_file)

    loaded, warn = load_config(cfg_file)
    assert warn is None
    assert loaded == original


def test_corrupted_config_falls_back_safely(tmp_path: Path) -> None:
    cfg_file = tmp_path / "config.json"
    cfg_file.write_text("{not valid json", encoding="utf-8")

    loaded, warn = load_config(cfg_file)
    assert warn is not None
    assert loaded.max_chars == DEFAULT_MAX_CHARS
    assert loaded.onboarding_shown is False


def test_invalid_field_types_fallback_per_field(tmp_path: Path) -> None:
    cfg_file = tmp_path / "config.json"
    cfg_file.write_text(
        '{"last_project_dir": "E:/repo", "max_chars": -5, "onboarding_shown": "yes"}',
        encoding="utf-8",
    )

    loaded, warn = load_config(cfg_file)
    assert warn is None
    assert loaded.last_project_dir == "E:/repo"
    assert loaded.max_chars == DEFAULT_MAX_CHARS
    assert loaded.onboarding_shown is False