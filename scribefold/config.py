"""Scribefold 用户配置持久化（JSON，仅存放在用户配置目录）。"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import sys
from typing import Any

from .core import DEFAULT_IGNORE_DIRS, DEFAULT_MAX_CHARS


@dataclass
class AppConfig:
    last_project_dir: str = ""
    last_output_dir: str = ""
    max_chars: int = DEFAULT_MAX_CHARS
    ignore_dirs: list[str] = field(default_factory=lambda: sorted(DEFAULT_IGNORE_DIRS))
    onboarding_shown: bool = False


def get_config_path() -> Path:
    """返回用户级配置文件路径（不写入任何被扫描的项目目录）。"""
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "Scribefold" / "config.json"


def load_config(config_path: Path | None = None) -> tuple[AppConfig, str | None]:
    """读取配置；文件不存在返回默认值，损坏时安全回退默认值并返回警告信息。"""
    path = config_path or get_config_path()
    if not path.exists():
        return AppConfig(), None

    try:
        raw_text = path.read_text(encoding="utf-8")
        data = json.loads(raw_text)
        if not isinstance(data, dict):
            raise ValueError("配置文件根节点必须是 JSON 对象")
        return _parse_config_dict(data), None
    except (OSError, ValueError, TypeError) as exc:
        return AppConfig(), f"配置文件读取失败，已回退默认设置（{exc}）"


def _parse_config_dict(data: dict[str, Any]) -> AppConfig:
    defaults = AppConfig()

    last_project_dir = data.get("last_project_dir", defaults.last_project_dir)
    if not isinstance(last_project_dir, str):
        last_project_dir = defaults.last_project_dir

    last_output_dir = data.get("last_output_dir", defaults.last_output_dir)
    if not isinstance(last_output_dir, str):
        last_output_dir = defaults.last_output_dir

    max_chars = data.get("max_chars", defaults.max_chars)
    if not isinstance(max_chars, int) or isinstance(max_chars, bool) or max_chars <= 0:
        max_chars = defaults.max_chars

    raw_ignore = data.get("ignore_dirs", defaults.ignore_dirs)
    if isinstance(raw_ignore, list) and all(isinstance(x, str) for x in raw_ignore):
        ignore_dirs = [x.strip() for x in raw_ignore if x.strip()]
    else:
        ignore_dirs = defaults.ignore_dirs

    onboarding_shown = data.get("onboarding_shown", defaults.onboarding_shown)
    if not isinstance(onboarding_shown, bool):
        onboarding_shown = defaults.onboarding_shown

    return AppConfig(
        last_project_dir=last_project_dir,
        last_output_dir=last_output_dir,
        max_chars=max_chars,
        ignore_dirs=ignore_dirs,
        onboarding_shown=onboarding_shown,
    )


def save_config(config: AppConfig, config_path: Path | None = None) -> None:
    """将配置写入用户目录（使用临时文件替换，避免写入中途损坏）。"""
    path = config_path or get_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)

    payload = {
        "last_project_dir": config.last_project_dir,
        "last_output_dir": config.last_output_dir,
        "max_chars": config.max_chars,
        "ignore_dirs": config.ignore_dirs,
        "onboarding_shown": config.onboarding_shown,
    }
    tmp_path = path.with_suffix(".json.tmp")
    tmp_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    tmp_path.replace(path)