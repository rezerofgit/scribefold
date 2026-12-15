"""Scribefold 手动检查更新模块（仅查询版本信息，不自动下载或替换程序）。"""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
import urllib.error
import urllib.request

GITHUB_REPO = "rezerofgit/scribefold"
REPO_URL = f"https://github.com/{GITHUB_REPO}"
ISSUES_URL = f"https://github.com/{GITHUB_REPO}/issues"
RELEASES_URL = f"https://github.com/{GITHUB_REPO}/releases"
LATEST_API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"


@dataclass(frozen=True)
class UpdateCheckResult:
    ok: bool
    has_update: bool = False
    latest_version: str = ""
    release_url: str = RELEASES_URL
    error: str = ""


def parse_version(version_str: str) -> tuple[int, ...]:
    """将 'v0.5.0' 或 '0.5.0-beta' 解析为可比较的数字元组。"""
    cleaned = version_str.strip().lstrip("vV")
    nums = re.findall(r"\d+", cleaned.split("-", 1)[0])
    return tuple(int(n) for n in nums) if nums else (0,)


def is_newer_version(latest: str, current: str) -> bool:
    return parse_version(latest) > parse_version(current)


def check_for_updates(
    current_version: str, *, timeout: float = 5.0
) -> UpdateCheckResult:
    """请求 GitHub Releases API 获取最新版本，失败时返回可读错误而不抛异常。"""
    req = urllib.request.Request(
        LATEST_API_URL,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"Scribefold/{current_version}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        tag = str(data.get("tag_name", "")).strip()
        url = str(data.get("html_url", RELEASES_URL)).strip() or RELEASES_URL
        if not tag:
            return UpdateCheckResult(ok=False, error="未从发布接口获取到有效版本号")
        return UpdateCheckResult(
            ok=True,
            has_update=is_newer_version(tag, current_version),
            latest_version=tag.lstrip("vV"),
            release_url=url,
        )
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        return UpdateCheckResult(
            ok=False,
            error=f"无法连接到 GitHub（{exc}），不影响本地功能使用。",
        )