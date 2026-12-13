"""Scribefold（折简）v0.1 核心处理逻辑（仅使用 Python 标准库）。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import fnmatch
import os
from pathlib import Path
from typing import Callable, Iterable, Sequence

DEFAULT_MAX_CHARS = 100_000
DEFAULT_MAX_FILE_BYTES = 10 * 1024 * 1024
BINARY_PROBE_BYTES = 8192

DEFAULT_IGNORE_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".idea",
        ".vscode",
        "__pycache__",
        ".pytest_cache",
        "node_modules",
        "target",
        "build",
        "dist",
        "venv",
        ".venv",
    }
)

DEFAULT_IGNORE_FILES: frozenset[str] = frozenset(
    {
        ".DS_Store",
        "Thumbs.db",
    }
)

DEFAULT_IGNORE_PATTERNS: tuple[str, ...] = (
    "*.min.js",
    "*.min.css",
    "*.lock",
    "*.log",
)

DEFAULT_IGNORE_EXTS: frozenset[str] = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".bmp",
        ".ico",
        ".webp",
        ".svg",
        ".pdf",
        ".zip",
        ".gz",
        ".tar",
        ".rar",
        ".7z",
        ".jar",
        ".war",
        ".class",
        ".exe",
        ".dll",
        ".so",
        ".dylib",
        ".o",
        ".a",
        ".pyc",
        ".pyo",
        ".mp3",
        ".mp4",
        ".avi",
        ".mov",
        ".wav",
        ".woff",
        ".woff2",
        ".ttf",
        ".eot",
        ".db",
        ".sqlite",
        ".bin",
        ".dat",
    }
)

LANG_MAP: dict[str, str] = {
    ".java": "java",
    ".py": "python",
    ".js": "javascript",
    ".ts": "typescript",
    ".jsx": "jsx",
    ".tsx": "tsx",
    ".vue": "vue",
    ".html": "html",
    ".css": "css",
    ".scss": "scss",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".hpp": "cpp",
    ".cs": "csharp",
    ".go": "go",
    ".rs": "rust",
    ".php": "php",
    ".kt": "kotlin",
    ".rb": "ruby",
    ".swift": "swift",
    ".scala": "scala",
    ".sql": "sql",
    ".xml": "xml",
    ".yml": "yaml",
    ".yaml": "yaml",
    ".json": "json",
    ".toml": "toml",
    ".ini": "ini",
    ".properties": "properties",
    ".gradle": "groovy",
    ".md": "markdown",
    ".txt": "text",
    ".sh": "bash",
    ".bat": "bat",
    ".ps1": "powershell",
    ".log": "text",
}


@dataclass(frozen=True)
class FileEntry:
    """扫描到的候选文件元数据。"""

    rel_path: str
    abs_path: Path
    name: str
    ext: str
    size: int


@dataclass(frozen=True)
class ScanIssue:
    """扫描或读取过程中产生的跳过/异常记录。"""

    rel_path: str
    reason: str
    kind: str  # "dir_error" | "binary" | "read_error"


@dataclass
class ScanResult:
    """目录扫描结果。"""

    project_name: str
    root_path: Path
    files: list[FileEntry] = field(default_factory=list)
    issues: list[ScanIssue] = field(default_factory=list)
    ignored_count: int = 0


@dataclass(frozen=True)
class MarkdownVolume:
    """单卷 Markdown 输出内容。"""

    index: int
    total_volumes: int
    filename: str
    content: str
    char_count: int
    included_files: tuple[str, ...]
    oversized_files: tuple[str, ...] = ()


@dataclass
class GenerateStats:
    """生成阶段统计信息。"""

    scanned_files: int = 0
    included_files: int = 0
    skipped_binary: int = 0
    skipped_read_error: int = 0
    ignored_items: int = 0
    oversized_files: list[str] = field(default_factory=list)
    issues: list[ScanIssue] = field(default_factory=list)


@dataclass
class GenerateResult:
    """完整导出结果。"""

    project_name: str
    generated_at: str
    volumes: list[MarkdownVolume]
    written_paths: list[Path]
    stats: GenerateStats


def _is_ignored_file(
    filename: str,
    ext: str,
    ignore_files: set[str],
    ignore_exts: set[str],
    ignore_patterns: Sequence[str],
) -> bool:
    if filename in ignore_files:
        return True
    if ext.lower() in ignore_exts:
        return True
    lower_name = filename.lower()
    return any(fnmatch.fnmatchcase(lower_name, pat.lower()) for pat in ignore_patterns)


def scan_project(
    root_dir: str | Path,
    *,
    ignore_dirs: Iterable[str] | None = None,
    ignore_files: Iterable[str] | None = None,
    ignore_exts: Iterable[str] | None = None,
    ignore_patterns: Sequence[str] = DEFAULT_IGNORE_PATTERNS,
    exclude_paths: Iterable[str | Path] = (),
) -> ScanResult:
    """递归扫描项目目录，保留层级顺序并应用集中管理的忽略规则。"""
    root = Path(root_dir).resolve()
    if not root.exists() or not root.is_dir():
        raise NotADirectoryError(f"项目目录不存在或不是有效目录：{root}")

    dir_set = set(DEFAULT_IGNORE_DIRS if ignore_dirs is None else ignore_dirs)
    file_set = set(DEFAULT_IGNORE_FILES if ignore_files is None else ignore_files)
    ext_set = {
        e.lower() if e.startswith(".") else f".{e.lower()}"
        for e in (DEFAULT_IGNORE_EXTS if ignore_exts is None else ignore_exts)
    }
    excluded_resolved = {Path(p).resolve() for p in exclude_paths}

    result = ScanResult(project_name=root.name or "project", root_path=root)

    def on_walk_error(err: OSError) -> None:
        target = Path(err.filename).resolve() if err.filename else root
        try:
            rel = target.relative_to(root).as_posix()
        except ValueError:
            rel = str(target)
        result.issues.append(
            ScanIssue(
                rel_path=rel or ".",
                reason=str(err) or "无法访问目录",
                kind="dir_error",
            )
        )

    for dirpath, dirnames, filenames in os.walk(
        root, topdown=True, onerror=on_walk_error
    ):
        current_dir = Path(dirpath).resolve()

        kept_dirs: list[str] = []
        for d in sorted(dirnames):
            child_dir = current_dir / d
            if d in dir_set or child_dir.resolve() in excluded_resolved:
                result.ignored_count += 1
                continue
            kept_dirs.append(d)
        dirnames[:] = kept_dirs

        for fn in sorted(filenames):
            full_path = current_dir / fn
            resolved_file = full_path.resolve()
            if resolved_file in excluded_resolved:
                result.ignored_count += 1
                continue

            ext = full_path.suffix
            if _is_ignored_file(fn, ext, file_set, ext_set, ignore_patterns):
                result.ignored_count += 1
                continue

            try:
                stat = full_path.stat()
            except OSError as exc:
                rel = full_path.relative_to(root).as_posix()
                result.issues.append(
                    ScanIssue(
                        rel_path=rel,
                        reason=f"无法获取文件信息：{exc}",
                        kind="read_error",
                    )
                )
                continue

            rel_path = full_path.relative_to(root).as_posix()
            result.files.append(
                FileEntry(
                    rel_path=rel_path,
                    abs_path=full_path,
                    name=fn,
                    ext=ext,
                    size=stat.st_size,
                )
            )

    result.files.sort(key=lambda item: item.rel_path)
    return result


def read_text_file(
    path: str | Path,
    *,
    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
    max_file_chars: int | None = None,
    probe_bytes: int = BINARY_PROBE_BYTES,
) -> tuple[str | None, str | None, str | None]:
    """安全读取文本文件。

    返回 `(content, skip_kind, skip_reason)`：
    - 读取成功时 `skip_kind` 和 `skip_reason` 为 `None`；
    - 跳过时 `content` 为 `None`，`skip_kind` 为 `"binary"` 或 `"read_error"`。
    """
    target = Path(path)
    try:
        file_size = target.stat().st_size
    except OSError as exc:
        return None, "read_error", f"无法获取文件大小：{exc}"

    if max_file_bytes > 0 and file_size > max_file_bytes:
        size_mb = file_size / (1024 * 1024)
        limit_mb = max_file_bytes / (1024 * 1024)
        return (
            None,
            "read_error",
            f"单文件体积过大（{size_mb:.2f} MB > 上限 {limit_mb:.2f} MB），已跳过",
        )

    try:
        raw = target.read_bytes()
    except OSError as exc:
        return None, "read_error", f"读取失败：{exc}"

    if b"\x00" in raw[:probe_bytes]:
        return None, "binary", "检测到二进制空字节 (NUL)"

    text: str | None = None
    last_error: Exception | None = None

    # 优先处理 UTF-8 与 UTF-8 BOM；若失败，再尝试常见文本编码回退
    for encoding in ("utf-8-sig", "gb18030", "utf-16", "latin-1"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError as exc:
            last_error = exc

    if text is None:
        # 最终兜底：严格检测 UTF-8 替换比例，避免乱码静默混入
        replaced = raw.decode("utf-8", errors="replace")
        replacement_count = replaced.count("\ufffd")
        if replacement_count == 0:
            text = replaced
        else:
            threshold = max(5, int(len(replaced) * 0.02))
            if replacement_count > threshold:
                reason = f"无法按文本编码解码（替换字符 {replacement_count} 个）：{last_error}"
                return None, "read_error", reason
            text = replaced

    text = text.replace("\r\n", "\n").replace("\r", "\n")

    if max_file_chars is not None and max_file_chars > 0 and len(text) > max_file_chars:
        text = (
            text[:max_file_chars] + "\n\n... [文件内容超过单文件读取上限，已截断] ..."
        )

    return text, None, None


def detect_language(rel_path: str) -> str:
    """根据文件扩展名推断代码围栏语言标识。"""
    suffix = Path(rel_path).suffix.lower()
    return LANG_MAP.get(suffix, "")


def fence_for_content(content: str) -> str:
    """根据内容中最长连续反引号序列，生成安全的代码块围栏。"""
    longest = 0
    current = 0
    for ch in content:
        if ch == "`":
            current += 1
            if current > longest:
                longest = current
        else:
            current = 0
    return "`" * max(3, longest + 1)


def build_directory_tree(rel_paths: Sequence[str], root_label: str = ".") -> str:
    """根据相对路径列表生成清晰的 ASCII 目录树。"""
    tree: dict[str, object] = {}
    for rel in sorted(set(rel_paths)):
        parts = [p for p in rel.split("/") if p]
        if not parts:
            continue
        cursor = tree
        for part in parts[:-1]:
            next_node = cursor.get(part)
            if not isinstance(next_node, dict):
                next_node = {}
                cursor[part] = next_node
            cursor = next_node
        cursor[parts[-1]] = None

    lines: list[str] = [root_label]

    def _walk(node: dict[str, object], prefix: str) -> None:
        # 目录优先，同级按名称排序
        entries = sorted(
            node.items(),
            key=lambda kv: (kv[1] is None, kv[0].lower(), kv[0]),
        )
        total = len(entries)
        for idx, (name, child) in enumerate(entries):
            is_last = idx == total - 1
            connector = "└── " if is_last else "├── "
            lines.append(f"{prefix}{connector}{name}")
            if isinstance(child, dict):
                extension = "    " if is_last else "│   "
                _walk(child, prefix + extension)

    _walk(tree, "")
    return "\n".join(lines)


def _format_file_block(rel_path: str, content: str) -> str:
    fence = fence_for_content(content)
    lang = detect_language(rel_path)
    lang_suffix = lang if lang else ""
    body = content.rstrip("\r\n")
    return f"### {rel_path}\n\n{fence}{lang_suffix}\n{body}\n{fence}\n\n"


def _build_volume_header(
    *,
    project_name: str,
    volume_index: int,
    total_volumes: int,
    file_count: int,
    volume_file_count: int,
    generated_at: str,
    tree_text: str,
) -> str:
    if total_volumes > 1:
        count_line = f"- 文件数量：{file_count}（本卷 {volume_file_count} 个）\n"
    else:
        count_line = f"- 文件数量：{file_count}\n"
    return (
        "# Project Context\n\n"
        "## Project Information\n\n"
        f"- 项目名称：{project_name}\n"
        f"- 卷号：第 {volume_index} / {total_volumes} 卷\n"
        f"{count_line}"
        f"- 生成时间：{generated_at}\n\n"
        "## Project Structure\n\n"
        "```\n"
        f"{tree_text}\n"
        "```\n\n"
        "## File Contents\n\n"
    )


def generate_markdown_volumes(
    project_name: str,
    file_items: Sequence[tuple[str, str]],
    *,
    max_chars: int = DEFAULT_MAX_CHARS,
    generated_at: str | None = None,
) -> tuple[list[MarkdownVolume], list[str]]:
    """将 `(rel_path, content)` 序列按字符数分卷生成 Markdown。

    分卷规则：
    1. 统一按 Python 字符串长度 `len(...)` 统计；
    2. 目录树、标题与文件内容均计入单卷字符数限制；
    3. 优先保证单个文件内容完整，不随意拆分单个文件；
    4. 若当前卷已有内容且加入新文件会超过 `max_chars`，则开启下一卷；
       若单个文件块本身超过 `max_chars`，允许写入独立一卷并记录提示。
    """
    if max_chars <= 0:
        raise ValueError("单卷最大字符数必须大于 0")

    timestamp = generated_at or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    sorted_items = sorted(file_items, key=lambda item: item[0])
    included_paths = [rel for rel, _ in sorted_items]
    tree_text = build_directory_tree(included_paths, root_label=f"{project_name}/")

    blocks: list[tuple[str, str, bool]] = []
    oversized_files: list[str] = []
    for rel_path, content in sorted_items:
        block = _format_file_block(rel_path, content)
        is_oversized = len(block) > max_chars
        if is_oversized:
            oversized_files.append(rel_path)
        blocks.append((rel_path, block, is_oversized))

    # 先按分卷边界分组，再回填准确的总卷数（total_volumes）
    groups: list[list[tuple[str, str, bool]]] = []
    current_group: list[tuple[str, str, bool]] = []

    def _estimate_chars(
        group: list[tuple[str, str, bool]], vol_idx: int, total_vols: int
    ) -> int:
        header = _build_volume_header(
            project_name=project_name,
            volume_index=vol_idx,
            total_volumes=total_vols,
            file_count=len(sorted_items),
            volume_file_count=len(group),
            generated_at=timestamp,
            tree_text=tree_text,
        )
        return len(header) + sum(len(b) for _, b, _ in group)

    if not blocks:
        groups.append([])
    else:
        for rel_path, block, is_oversized in blocks:
            if not current_group:
                current_group.append((rel_path, block, is_oversized))
                continue

            # 用当前暂定总卷数估算是否超限
            tentative_total = len(groups) + 1
            tentative_idx = len(groups) + 1
            projected = _estimate_chars(
                current_group, tentative_idx, tentative_total
            ) + len(block)
            if projected > max_chars:
                groups.append(current_group)
                current_group = [(rel_path, block, is_oversized)]
            else:
                current_group.append((rel_path, block, is_oversized))

        if current_group:
            groups.append(current_group)

    total_volumes = len(groups)
    volumes: list[MarkdownVolume] = []

    for idx, group in enumerate(groups, start=1):
        header = _build_volume_header(
            project_name=project_name,
            volume_index=idx,
            total_volumes=total_volumes,
            file_count=len(sorted_items),
            volume_file_count=len(group),
            generated_at=timestamp,
            tree_text=tree_text,
        )
        body = "".join(block for _, block, _ in group)
        full_text = header + body
        vol_files = tuple(rel for rel, _, _ in group)
        vol_oversized = tuple(rel for rel, _, flag in group if flag)
        filename = (
            f"{project_name}_context.md"
            if total_volumes == 1
            else f"{project_name}_context_part{idx:02d}.md"
        )
        volumes.append(
            MarkdownVolume(
                index=idx,
                total_volumes=total_volumes,
                filename=filename,
                content=full_text,
                char_count=len(full_text),
                included_files=vol_files,
                oversized_files=vol_oversized,
            )
        )

    return volumes, oversized_files


def run_project_export(
    root_dir: str | Path,
    output_dir: str | Path,
    *,
    max_chars: int = DEFAULT_MAX_CHARS,
    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
    max_file_chars: int | None = None,
    ignore_dirs: Iterable[str] | None = None,
    ignore_files: Iterable[str] | None = None,
    ignore_exts: Iterable[str] | None = None,
    ignore_patterns: Sequence[str] = DEFAULT_IGNORE_PATTERNS,
    on_progress: Callable[[str], None] | None = None,
) -> GenerateResult:
    """执行完整的扫描、读取、分卷与本地 Markdown 文件写入。"""
    out_path = Path(output_dir).resolve()
    out_path.mkdir(parents=True, exist_ok=True)

    if on_progress:
        on_progress("正在扫描项目目录...")

    scan = scan_project(
        root_dir,
        ignore_dirs=ignore_dirs,
        ignore_files=ignore_files,
        ignore_exts=ignore_exts,
        ignore_patterns=ignore_patterns,
        exclude_paths=[out_path],
    )

    stats = GenerateStats(
        scanned_files=len(scan.files),
        ignored_items=scan.ignored_count,
        issues=list(scan.issues),
    )

    text_items: list[tuple[str, str]] = []
    for entry in scan.files:
        if on_progress:
            on_progress(f"正在读取：{entry.rel_path}")
        content, skip_kind, skip_reason = read_text_file(
            entry.abs_path,
            max_file_bytes=max_file_bytes,
            max_file_chars=max_file_chars,
        )
        if content is None:
            if skip_kind == "binary":
                stats.skipped_binary += 1
            else:
                stats.skipped_read_error += 1
            stats.issues.append(
                ScanIssue(
                    rel_path=entry.rel_path,
                    reason=skip_reason or "跳过文件",
                    kind=skip_kind or "read_error",
                )
            )
            continue
        text_items.append((entry.rel_path, content))

    stats.included_files = len(text_items)
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    if on_progress:
        on_progress("正在生成 Markdown 分卷...")

    volumes, oversized = generate_markdown_volumes(
        scan.project_name,
        text_items,
        max_chars=max_chars,
        generated_at=generated_at,
    )
    stats.oversized_files = oversized

    written_paths: list[Path] = []
    for vol in volumes:
        target_file = out_path / vol.filename
        target_file.write_text(vol.content, encoding="utf-8")
        written_paths.append(target_file)
        if on_progress:
            on_progress(f"已写入：{target_file.name}（{vol.char_count} 字符）")

    return GenerateResult(
        project_name=scan.project_name,
        generated_at=generated_at,
        volumes=volumes,
        written_paths=written_paths,
        stats=stats,
    )