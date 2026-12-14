"""Scribefold 核心处理逻辑单元测试（截至 v0.4）。"""

from __future__ import annotations

import os
from pathlib import Path
import stat
import sys
import threading

import pytest

from scribefold.core import (
    DEFAULT_IGNORE_DIRS,
    ScanLimitExceededError,
    TaskCancelledError,
    build_directory_tree,
    export_scanned_files,
    fence_for_content,
    generate_markdown_volumes,
    is_sensitive_file,
    read_text_file,
    run_project_export,
    scan_project,
)


def _write_file(base: Path, rel: str, data: bytes | str) -> Path:
    target = base / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, bytes):
        target.write_bytes(data)
    else:
        target.write_text(data, encoding="utf-8")
    return target


def test_scan_nested_empty_and_ignored_dirs(tmp_path: Path) -> None:
    project = tmp_path / "demo_proj"
    _write_file(project, "src/Main.java", "public class Main {}")
    _write_file(project, "src/nested/deep/Helper.java", "class Helper {}")
    _write_file(project, "empty_dir/sub_empty/.keep", "")
    (project / "empty_dir" / "sub_empty" / ".keep").unlink()

    for ignored in sorted(DEFAULT_IGNORE_DIRS):
        _write_file(project, f"{ignored}/ignored.txt", "should ignore")

    _write_file(project, "web/app.min.js", "console.log(1)")
    _write_file(project, "logs/app.log", "info")
    _write_file(project, "yarn.lock", "lock")

    scan = scan_project(project)
    rels = [f.rel_path for f in scan.files]

    assert "src/Main.java" in rels
    assert "src/nested/deep/Helper.java" in rels
    assert all(not r.startswith(f"{d}/") for d in DEFAULT_IGNORE_DIRS for r in rels)
    assert "web/app.min.js" not in rels
    assert "logs/app.log" not in rels
    assert "yarn.lock" not in rels


def test_read_text_handles_binary_utf8_bom_and_chinese_paths(tmp_path: Path) -> None:
    project = tmp_path / "中文 项目"
    _write_file(project, "说明 文档/utf8.md", "# 标题\n你好世界")
    _write_file(project, "说明 文档/bom.txt", b"\xef\xbb\xbf" + "BOM文本内容".encode("utf-8"))
    _write_file(project, "说明 文档/binary.bin", b"\x89PNG\r\n\x1a\n\x00\x00\x00IHDR")

    scan = scan_project(project)
    by_rel = {f.rel_path: f for f in scan.files}

    assert set(by_rel.keys()) == {
    "说明 文档/bom.txt",
    "说明 文档/utf8.md",
    }

    utf8_text, kind1, _ = read_text_file(by_rel["说明 文档/utf8.md"].abs_path)
    assert kind1 is None
    assert utf8_text == "# 标题\n你好世界"

    bom_text, kind2, _ = read_text_file(by_rel["说明 文档/bom.txt"].abs_path)
    assert kind2 is None
    assert bom_text == "BOM文本内容"

    bin_text, kind3, _ = read_text_file(project / "说明 文档" / "binary.bin")
    assert bin_text is None
    assert kind3 == "binary"


def test_unreadable_file_does_not_crash_export(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = tmp_path / "perm_proj"
    out_dir = tmp_path / "out"
    _write_file(project, "ok.py", "print('ok')\n")
    _write_file(project, "blocked.py", "print('secret')\n")

    original_read_bytes = Path.read_bytes

    def fake_read_bytes(self: Path) -> bytes:
        if self.name == "blocked.py":
            raise PermissionError("Access is denied")
        return original_read_bytes(self)

    monkeypatch.setattr(Path, "read_bytes", fake_read_bytes)

    result = run_project_export(project, out_dir)
    assert result.stats.included_files == 1
    assert result.stats.skipped_read_error == 1
    assert len(result.written_paths) == 1

    exported_text = result.written_paths[0].read_text(encoding="utf-8")
    assert "ok.py" in exported_text
    assert "blocked.py" not in exported_text

def test_dynamic_fence_for_backticks() -> None:
    sample = "这里包含三引号 ```python\nprint(1)\n```\n和四引号 ````\nhi\n````"
    fence = fence_for_content(sample)
    assert len(fence) >= 5
    assert fence == "`" * 5


def test_volumes_preserve_files_and_handle_oversized_single_file(tmp_path: Path) -> None:
    project = tmp_path / "big_proj"
    out_dir = tmp_path / "out"

    _write_file(project, "a.py", "x = 1\n" * 80)
    _write_file(project, "b.py", "y = 2\n" * 80)
    # 单个文件超过 max_chars，应当完整保留在独立卷中，不被截断
    huge_content = "z = 'A'\n" * 2000
    _write_file(project, "huge.py", huge_content)
    _write_file(project, "c.py", "w = 3\n" * 80)

    result = run_project_export(project, out_dir, max_chars=1200)

    assert len(result.volumes) >= 2
    assert len(result.written_paths) == len(result.volumes)
    assert all(p.exists() for p in result.written_paths)

    all_exported = "\n".join(p.read_text(encoding="utf-8") for p in result.written_paths)
    for rel in ("a.py", "b.py", "huge.py", "c.py"):
        assert f"### {rel}" in all_exported

    assert "huge.py" in result.stats.oversized_files
    # 验证目录树与实际纳入文件数量一致
    for vol in result.volumes:
        assert f"- 文件数量：4" in vol.content
        tree = build_directory_tree(["a.py", "b.py", "c.py", "huge.py"], root_label="big_proj/")
        assert tree in vol.content


def test_generate_markdown_volumes_unit_consistency() -> None:
    items = [
        ("src/App.java", "class App {}"),
        ("README.md", "# Demo"),
    ]
    volumes, oversized = generate_markdown_volumes("demo", items, max_chars=50_000)
    assert oversized == []
    assert len(volumes) == 1
    assert volumes[0].char_count == len(volumes[0].content)
    assert "### README.md" in volumes[0].content
    assert "### src/App.java" in volumes[0].content

def test_large_file_over_200k_chars_is_not_truncated(tmp_path: Path) -> None:
    project = tmp_path / "large_code_proj"
    out_dir = tmp_path / "out"

    # 构造超过 200,000 字符的源码文件，末尾带唯一标记验证未被截断
    tail_marker = "# END_OF_LARGE_FILE_MARKER"
    huge_content = ("x = 1234567890\n" * 15_000) + tail_marker
    assert len(huge_content) > 200_000

    _write_file(project, "huge_module.py", huge_content)
    _write_file(project, "small.py", "print('ok')\n")

    result = run_project_export(project, out_dir, max_chars=100_000)

    assert "huge_module.py" in result.stats.oversized_files
    assert result.stats.included_files == 2

    all_exported = "\n".join(p.read_text(encoding="utf-8") for p in result.written_paths)
    assert tail_marker in all_exported
    assert "已截断" not in all_exported


def test_file_exceeding_byte_limit_is_skipped_safely(tmp_path: Path) -> None:
    project = tmp_path / "huge_bytes_proj"
    out_dir = tmp_path / "out"

    _write_file(project, "normal.py", "a = 1\n")
    _write_file(project, "too_big.txt", "A" * 2048)

    # 将字节上限设为 1024，验证在读取前即被拦截跳过
    result = run_project_export(project, out_dir, max_file_bytes=1024)

    assert result.stats.included_files == 1
    assert result.stats.skipped_read_error == 1
    assert any("体积过大" in issue.reason for issue in result.stats.issues)

def test_sensitive_files_are_detected_and_excluded_by_default(tmp_path: Path) -> None:
    project = tmp_path / "sec_proj"
    out_dir = tmp_path / "out"

    _write_file(project, "app.py", "print('hello')\n")
    _write_file(project, ".env", "API_KEY=123\n")
    _write_file(project, ".env.production", "DB_PASS=abc\n")
    _write_file(project, "certs/server.key", "PRIVATE KEY\n")
    _write_file(project, "config/my_secret.json", '{"token": "x"}\n')
    _write_file(project, "auth/credentials.yaml", "user: admin\n")

    scan = scan_project(project)
    by_rel = {f.rel_path: f for f in scan.files}

    assert by_rel["app.py"].is_sensitive is False
    for rel in (
        ".env",
        ".env.production",
        "certs/server.key",
        "config/my_secret.json",
        "auth/credentials.yaml",
    ):
        assert by_rel[rel].is_sensitive is True
        assert is_sensitive_file(rel, Path(rel).name) is True

    result = run_project_export(project, out_dir)
    assert result.stats.included_files == 1
    assert result.stats.skipped_sensitive == 5
    exported = result.written_paths[0].read_text(encoding="utf-8")
    assert "app.py" in exported
    assert "API_KEY=123" not in exported


def test_export_scanned_files_respects_manual_selection(tmp_path: Path) -> None:
    project = tmp_path / "select_proj"
    out_dir = tmp_path / "out"

    _write_file(project, "keep.py", "a = 1\n")
    _write_file(project, "drop.py", "b = 2\n")
    _write_file(project, ".env", "SECRET=1\n")

    scan = scan_project(project)
    # 模拟用户在预览界面只勾选 keep.py，排除 drop.py 和 .env
    selected = [f for f in scan.files if f.rel_path == "keep.py"]

    result = export_scanned_files(scan, selected, out_dir)
    assert result.stats.included_files == 1
    assert result.stats.skipped_sensitive == 1
    exported = result.written_paths[0].read_text(encoding="utf-8")
    assert "### keep.py" in exported
    assert "### drop.py" not in exported
    assert "SECRET=1" not in exported


def test_cancel_export_cleans_temp_files_and_preserves_existing(tmp_path: Path) -> None:
    project = tmp_path / "cancel_proj"
    out_dir = tmp_path / "out"
    out_dir.mkdir(parents=True, exist_ok=True)

    # 输出目录中原本就有的文件，取消时绝不能被误删
    existing_file = out_dir / "existing_notes.md"
    existing_file.write_text("do not delete", encoding="utf-8")

    _write_file(project, "a.py", "a = 1\n")
    _write_file(project, "b.py", "b = 2\n")

    scan = scan_project(project)
    cancel_event = threading.Event()

    def progress_and_cancel(msg: str) -> None:
        if msg.startswith("正在读取："):
            cancel_event.set()

    with pytest.raises(TaskCancelledError):
        export_scanned_files(
            scan,
            scan.files,
            out_dir,
            on_progress=progress_and_cancel,
            cancel_event=cancel_event,
        )

    assert existing_file.exists()
    assert existing_file.read_text(encoding="utf-8") == "do not delete"
    assert not any(p.name.startswith(".scribefold_tmp_") for p in out_dir.iterdir())
    assert not (out_dir / "cancel_proj_context.md").exists()

def test_export_scanned_files_blocks_sensitive_without_explicit_allow(tmp_path: Path) -> None:
    project = tmp_path / "sec_guard_proj"
    out_dir = tmp_path / "out"

    _write_file(project, "app.py", "print(1)\n")
    _write_file(project, ".env", "SECRET=xyz\n")

    scan = scan_project(project)

    with pytest.raises(ValueError, match="未授权导出敏感文件"):
        export_scanned_files(scan, scan.files, out_dir)

    result = export_scanned_files(scan, scan.files, out_dir, allow_sensitive=True)
    assert result.stats.included_files == 2
    assert "SECRET=xyz" in result.written_paths[0].read_text(encoding="utf-8")


def test_temp_file_cleaned_up_when_write_fails_midway(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = tmp_path / "write_fail_proj"
    out_dir = tmp_path / "out"

    _write_file(project, "a.py", "a = 1\n")
    scan = scan_project(project)

    original_write_text = Path.write_text

    def failing_write_text(self: Path, data: str, *args: object, **kwargs: object) -> int:
        if self.name.startswith(".scribefold_tmp_"):
            original_write_text(self, "partial", *args, **kwargs)
            raise OSError("disk full")
        return original_write_text(self, data, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", failing_write_text)

    with pytest.raises(OSError, match="disk full"):
        export_scanned_files(scan, scan.files, out_dir)

    assert not any(p.name.startswith(".scribefold_tmp_") for p in out_dir.iterdir())

def test_system_forced_ignore_dirs_enforced_even_when_ignore_cleared(tmp_path: Path) -> None:
    project = tmp_path / "sys_dir_proj"
    _write_file(project, "app.py", "print(1)\n")
    _write_file(project, "$RECYCLE.BIN/deleted.txt", "trash\n")
    _write_file(project, "System Volume Information/meta.dat", "sys\n")

    # 模拟用户清空所有忽略目录
    scan = scan_project(project, ignore_dirs=set())
    rels = [f.rel_path for f in scan.files]

    assert rels == ["app.py"]
    assert scan.ignored_count >= 2


def test_special_non_regular_files_are_skipped_safely(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = tmp_path / "sock_proj"
    _write_file(project, "ok.py", "a = 1\n")
    _write_file(project, "mysql.sock", "")

    original_lstat = Path.lstat

    class FakeSocketStat:
        st_mode = stat.S_IFSOCK | 0o600
        st_size = 0

    def fake_lstat(self: Path) -> object:
        if self.name == "mysql.sock":
            return FakeSocketStat()
        return original_lstat(self)

    monkeypatch.setattr(Path, "lstat", fake_lstat)

    scan = scan_project(project)
    assert [f.rel_path for f in scan.files] == ["ok.py"]
    assert scan.ignored_count >= 1
    assert scan.issues == []


def test_scan_limit_raises_with_partial_result(tmp_path: Path) -> None:
    project = tmp_path / "many_files_proj"
    for i in range(10):
        _write_file(project, f"file_{i:02d}.py", f"x = {i}\n")

    progress_calls: list[tuple[int, int]] = []
    with pytest.raises(ScanLimitExceededError) as exc_info:
        scan_project(
            project,
            max_files=5,
            on_progress=lambda f, ig: progress_calls.append((f, ig)),
        )

    err = exc_info.value
    assert err.limit == 5
    assert len(err.partial_result.files) == 5
    assert len(progress_calls) >= 1