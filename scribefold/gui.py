"""Scribefold (折简) 桌面端 GUI。"""

from __future__ import annotations

import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk
import webbrowser

from . import __version__
from .config import load_config, save_config
from .core import (
    DEFAULT_MAX_SCAN_FILES,
    FileEntry,
    GenerateResult,
    ScanLimitExceededError,
    ScanResult,
    TaskCancelledError,
    export_scanned_files,
    scan_project,
)
from .dialogs import show_about_dialog, show_help_dialog, show_onboarding_dialog
from .updater import (
    ISSUES_URL,
    RELEASES_URL,
    REPO_URL,
    UpdateCheckResult,
    check_for_updates,
)

MAX_DISPLAY_ROWS = 2_000
SEARCH_DEBOUNCE_MS = 300


def _open_directory(path: Path) -> None:
    """Open a local directory in the system file explorer."""
    target = str(path)
    if sys.platform == "win32":
        os.startfile(target)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", target])
    else:
        subprocess.Popen(["xdg-open", target])


def _format_size(size_bytes: int) -> str:
    if size_bytes < 1024:
        return f"{size_bytes} B"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes / (1024 * 1024):.2f} MB"


def _format_elapsed(seconds: float) -> str:
    total = max(0, int(seconds))
    mins, secs = divmod(total, 60)
    return f"{mins:02d}:{secs:02d}"


def _is_large_scope_dir(path: Path) -> bool:
    """检测是否为磁盘根目录或用户主目录等过大扫描范围。"""
    resolved = path.resolve()
    if resolved.parent == resolved:
        return True
    try:
        if resolved == Path.home().resolve():
            return True
    except RuntimeError:
        pass
    return False


class ScribefoldApp:
    """Scribefold 桌面端主窗口。"""

    def __init__(self, root: tk.Tk, *, dnd_enabled: bool = False) -> None:
        self.root = root
        self._dnd_enabled = dnd_enabled
        self.root.title("Scribefold · 折简 — 把分散的资料，整理成 AI 能读懂的上下文")
        self.root.geometry("960x730")
        self.root.minsize(820, 620)

        self._apply_theme()

        self._queue: queue.Queue[tuple[str, object]] = queue.Queue()
        self._is_running = False
        self._is_scanning = False
        self._scan_start_time = 0.0
        self._scan_found = 0
        self._scan_ignored = 0
        self._cancel_event: threading.Event | None = None
        self._last_output_dir: Path | None = None
        self._processed_count = 0

        # Preview & filter state
        self._current_scan: ScanResult | None = None
        self._scan_truncated = False
        self._selected_paths: set[str] = set()
        self._filtered_entries: list[FileEntry] = []
        self._entry_by_iid: dict[str, FileEntry] = {}
        self._search_after_id: str | None = None

        # [v0.5] 加载持久化配置
        self._config, self._config_warning = load_config()

        self.var_project_dir = tk.StringVar(value=self._config.last_project_dir)
        self.var_output_dir = tk.StringVar(value=self._config.last_output_dir)
        self.var_max_chars = tk.StringVar(value=str(self._config.max_chars))
        self.var_ignore_dirs = tk.StringVar(
            value=", ".join(self._config.ignore_dirs)
        )
        self.var_search = tk.StringVar()
        self.var_status_filter = tk.StringVar(value="全部文件")
        self.var_type_filter = tk.StringVar(value="全部类型")
        self.var_status = tk.StringVar(
            value="等待开始：请选择本地项目目录并点击「1. 扫描预览」"
        )
        self.var_preview_summary = tk.StringVar(value="尚未扫描文件")

        self._build_ui()

        self._build_menu()
        if not self._config.onboarding_shown:
            self.root.after(200, self._show_first_time_onboarding)

        # [v0.5] 窗口关闭时保存配置；配置损坏提示
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        if self._config_warning:
            self._append_log(f"[配置提示] {self._config_warning}")

        self.var_project_dir.trace_add("write", self._on_scan_inputs_changed)
        self.var_ignore_dirs.trace_add("write", self._on_scan_inputs_changed)
        self.var_search.trace_add("write", self._on_search_changed)

        if self._dnd_enabled:
            self._bind_drag_and_drop()

    def _apply_theme(self) -> None:
        style = ttk.Style(self.root)
        # 优先使用内置 clam 主题（纯矢量绘制，无贴图拉伸卡顿，且支持自定义配色）
        if "clam" in style.theme_names():
            style.theme_use("clam")

        bg = "#F8FAFC"
        surface = "#FFFFFF"
        border = "#CBD5E1"
        text_fg = "#0F172A"
        muted_fg = "#475569"
        accent = "#2563EB"
        accent_hover = "#1D4ED8"
        btn_bg = "#E2E8F0"
        btn_hover = "#CBD5E1"

        self.root.configure(bg=bg)

        default_font = ("Microsoft YaHei UI", 9) if sys.platform == "win32" else ("TkDefaultFont", 10)
        style.configure(".", font=default_font, background=bg, foreground=text_fg)
        style.configure("TFrame", background=bg)
        style.configure("TLabel", background=bg, foreground=text_fg)

        style.configure(
            "TEntry",
            fieldbackground=surface,
            foreground=text_fg,
            bordercolor=border,
            lightcolor=border,
            darkcolor=border,
            padding=(6, 4),
        )
        style.configure(
            "TCombobox",
            fieldbackground=surface,
            background=btn_bg,
            foreground=text_fg,
            bordercolor=border,
            padding=(6, 4),
        )
        style.map("TCombobox", fieldbackground=[("readonly", surface)])

        style.configure(
            "TButton",
            background=btn_bg,
            foreground=text_fg,
            bordercolor=border,
            focusthickness=0,
            padding=(10, 5),
        )
        style.map(
            "TButton",
            background=[("active", btn_hover), ("disabled", "#F1F5F9")],
            foreground=[("disabled", "#94A3B8")],
        )

        style.configure(
            "Accent.TButton",
            background=accent,
            foreground="#FFFFFF",
            bordercolor=accent,
            focusthickness=0,
            padding=(10, 5),
        )
        style.map(
            "Accent.TButton",
            background=[("active", accent_hover), ("disabled", "#93C5FD")],
            foreground=[("disabled", "#EFF6FF")],
        )

        style.configure(
            "Treeview",
            background=surface,
            fieldbackground=surface,
            foreground=text_fg,
            bordercolor=border,
            rowheight=24,
        )
        style.configure(
            "Treeview.Heading",
            background="#F1F5F9",
            foreground=muted_fg,
            bordercolor=border,
            relief="flat",
            padding=(6, 5),
        )
        style.map(
            "Treeview",
            background=[("selected", "#DBEAFE")],
            foreground=[("selected", text_fg)],
        )

    def _build_ui(self) -> None:
        container = ttk.Frame(self.root, padding=14)
        container.pack(fill="both", expand=True)
        container.columnconfigure(1, weight=1)
        container.rowconfigure(7, weight=3)
        container.rowconfigure(9, weight=2)

        # Row 0: Project directory
        ttk.Label(container, text="项目目录：").grid(
            row=0, column=0, sticky="e", padx=(0, 8), pady=5
        )
        self.entry_proj = ttk.Entry(container, textvariable=self.var_project_dir)
        self.entry_proj.grid(row=0, column=1, sticky="ew", pady=5)
        ttk.Button(
            container, text="选择目录...", command=self._pick_project_dir, width=12
        ).grid(row=0, column=2, padx=(8, 0), pady=5)

        # Row 1: Output directory
        ttk.Label(container, text="输出目录：").grid(
            row=1, column=0, sticky="e", padx=(0, 8), pady=5
        )
        ttk.Entry(container, textvariable=self.var_output_dir).grid(
            row=1, column=1, sticky="ew", pady=5
        )
        ttk.Button(
            container, text="选择目录...", command=self._pick_output_dir, width=12
        ).grid(row=1, column=2, padx=(8, 0), pady=5)

        # Row 2: Max chars
        ttk.Label(container, text="单卷最大字符数：").grid(
            row=2, column=0, sticky="e", padx=(0, 8), pady=5
        )
        chars_frame = ttk.Frame(container)
        chars_frame.grid(row=2, column=1, columnspan=2, sticky="w", pady=5)
        ttk.Entry(chars_frame, textvariable=self.var_max_chars, width=16).pack(
            side="left"
        )
        hint = "（控制单份文档大小，不等于模型精确 Token 数）"
        if self._dnd_enabled:
            hint += "  |  支持拖入文件夹"
        ttk.Label(chars_frame, text=hint).pack(side="left", padx=(8, 0))

        # Row 3: Ignore dirs
        ttk.Label(container, text="忽略目录：").grid(
            row=3, column=0, sticky="e", padx=(0, 8), pady=5
        )
        ttk.Entry(container, textvariable=self.var_ignore_dirs).grid(
            row=3, column=1, columnspan=2, sticky="ew", pady=5
        )

        # Row 4: Action buttons
        action_frame = ttk.Frame(container)
        action_frame.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(8, 6))

        self.btn_scan = ttk.Button(
            action_frame,
            text="1. 扫描预览",
            command=self._start_scan,
            width=14,
        )
        self.btn_scan.pack(side="left")

        self.btn_generate = ttk.Button(
            action_frame,
            text="2. 开始生成",
            command=self._start_export,
            style="Accent.TButton",
            state="disabled",
            width=14,
        )
        self.btn_generate.pack(side="left", padx=(8, 0))

        self.btn_cancel = ttk.Button(
            action_frame,
            text="取消任务",
            command=self._cancel_task,
            state="disabled",
            width=12,
        )
        self.btn_cancel.pack(side="left", padx=(8, 0))

        self.btn_open_output = ttk.Button(
            action_frame,
            text="打开输出目录",
            command=self._open_last_output,
            state="disabled",
            width=14,
        )
        self.btn_open_output.pack(side="left", padx=(8, 0))

        ttk.Label(action_frame, text="本地处理，不上传文件").pack(side="right")

        # Row 5: Search & Filter bar
        filter_frame = ttk.Frame(container)
        filter_frame.grid(row=5, column=0, columnspan=3, sticky="ew", pady=(4, 4))

        ttk.Label(filter_frame, text="搜索：").pack(side="left")
        self.entry_search = ttk.Entry(
            filter_frame, textvariable=self.var_search, width=20, state="disabled"
        )
        self.entry_search.pack(side="left", padx=(4, 10))

        ttk.Label(filter_frame, text="状态：").pack(side="left")
        self.combo_status = ttk.Combobox(
            filter_frame,
            textvariable=self.var_status_filter,
            values=("全部文件", "已选中", "未选中", "敏感文件"),
            state="disabled",
            width=9,
        )
        self.combo_status.pack(side="left", padx=(4, 10))
        self.combo_status.bind("<<ComboboxSelected>>", lambda _e: self._apply_filters())

        ttk.Label(filter_frame, text="类型：").pack(side="left")
        self.combo_type = ttk.Combobox(
            filter_frame,
            textvariable=self.var_type_filter,
            values=("全部类型",),
            state="disabled",
            width=10,
        )
        self.combo_type.pack(side="left", padx=(4, 0))
        self.combo_type.bind("<<ComboboxSelected>>", lambda _e: self._apply_filters())

        self.btn_select_all = ttk.Button(
            filter_frame,
            text="全选(非敏感)",
            command=self._select_filtered_safe,
            state="disabled",
        )
        self.btn_select_all.pack(side="right", padx=(6, 0))

        self.btn_deselect_all = ttk.Button(
            filter_frame,
            text="全不选",
            command=self._deselect_filtered,
            state="disabled",
        )
        self.btn_deselect_all.pack(side="right")

        # Row 6: Preview summary bar
        summary_bar = ttk.Frame(container)
        summary_bar.grid(row=6, column=0, columnspan=3, sticky="ew", pady=(0, 2))
        ttk.Label(summary_bar, textvariable=self.var_preview_summary).pack(side="left")

        # Row 7: Preview Treeview
        tree_frame = ttk.Frame(container, height=260)
        tree_frame.grid(row=7, column=0, columnspan=3, sticky="nsew", pady=(2, 6))
        tree_frame.grid_propagate(False)
        tree_frame.columnconfigure(0, weight=1)
        tree_frame.rowconfigure(0, weight=1)

        columns = ("index", "include", "rel_path", "name", "size", "file_type", "status")
        self.tree = ttk.Treeview(
            tree_frame, columns=columns, show="headings", selectmode="browse"
        )
        self.tree.heading("index", text="序号")
        self.tree.heading("include", text="选择")
        self.tree.heading("rel_path", text="相对路径")
        self.tree.heading("name", text="文件名")
        self.tree.heading("size", text="大小")
        self.tree.heading("file_type", text="类型")
        self.tree.heading("status", text="状态")

        self.tree.column("index", width=55, anchor="center", stretch=False)
        self.tree.column("include", width=55, anchor="center", stretch=False)
        self.tree.column("rel_path", width=340, anchor="w", stretch=True)
        self.tree.column("name", width=155, anchor="w", stretch=False)
        self.tree.column("size", width=85, anchor="e", stretch=False)
        self.tree.column("file_type", width=85, anchor="center", stretch=False)
        self.tree.column("status", width=105, anchor="center", stretch=False)

        self.tree.tag_configure("sensitive", foreground="#B45309")
        self.tree.bind("<ButtonRelease-1>", self._on_tree_click)

        y_scroll = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=y_scroll.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        y_scroll.grid(row=0, column=1, sticky="ns")

        # Row 8: Status bar
        status_frame = ttk.Frame(container)
        status_frame.grid(row=8, column=0, columnspan=3, sticky="ew", pady=(2, 4))
        ttk.Label(status_frame, textvariable=self.var_status).pack(side="left")

        # Row 9: Log area
        log_frame = ttk.Frame(container, height=140)
        log_frame.grid(row=9, column=0, columnspan=3, sticky="nsew")
        log_frame.grid_propagate(False)
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)

        self.log_text = scrolledtext.ScrolledText(
            log_frame,
            state="disabled",
            wrap="word",
            font=("Consolas", 9),
        )
        self.log_text.grid(row=0, column=0, sticky="nsew")

    def _bind_drag_and_drop(self) -> None:
        try:
            from tkinterdnd2 import DND_FILES  # type: ignore[import-not-found]

            self.root.drop_target_register(DND_FILES)  # type: ignore[attr-defined]
            self.root.dnd_bind("<<Drop>>", self._on_drop_folder)  # type: ignore[attr-defined]
        except Exception:
            pass

    def _on_drop_folder(self, event: object) -> None:
        if self._is_running:
            return
        raw_data = getattr(event, "data", "")
        if not raw_data:
            return
        paths = self.root.tk.splitlist(raw_data)
        if not paths:
            return
        dropped = Path(paths[0])
        if dropped.is_dir():
            self._set_project_dir(dropped)
        elif dropped.is_file():
            self._set_project_dir(dropped.parent)

    def _on_scan_inputs_changed(self, *_args: object) -> None:
        if not self._is_running and self._current_scan is not None:
            self._clear_preview()
            self.var_status.set("配置已变更：请重新点击「1. 扫描预览」")

    def _on_search_changed(self, *_args: object) -> None:
        if self._current_scan is None or self._is_running:
            return
        if self._search_after_id is not None:
            self.root.after_cancel(self._search_after_id)
        self._search_after_id = self.root.after(SEARCH_DEBOUNCE_MS, self._apply_filters)

    def _set_project_dir(self, project_path: Path) -> None:
        self.var_project_dir.set(str(project_path))
        if not self.var_output_dir.get().strip():
            default_out = project_path.parent / f"{project_path.name}_scribefold"
            self.var_output_dir.set(str(default_out))
        self._clear_preview()
        self.var_status.set("等待开始：请点击「1. 扫描预览」查看将要打包的文件")

    def _pick_project_dir(self) -> None:
        selected = filedialog.askdirectory(title="选择本地项目根目录")
        if selected:
            self._set_project_dir(Path(selected))

    def _pick_output_dir(self) -> None:
        selected = filedialog.askdirectory(title="选择输出目录")
        if selected:
            self.var_output_dir.set(str(Path(selected)))

    def _open_last_output(self) -> None:
        if self._last_output_dir and self._last_output_dir.exists():
            try:
                _open_directory(self._last_output_dir)
            except OSError as exc:
                messagebox.showerror("打开失败", f"无法打开输出目录：\n{exc}")

    def _append_log(self, message: str) -> None:
        self.log_text.configure(state="normal")
        self.log_text.insert("end", message + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _clear_log(self) -> None:
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

    def _clear_preview(self) -> None:
        if self._search_after_id is not None:
            self.root.after_cancel(self._search_after_id)
            self._search_after_id = None
        self._current_scan = None
        self._scan_truncated = False
        self._selected_paths.clear()
        self._filtered_entries.clear()
        self._entry_by_iid.clear()
        for iid in self.tree.get_children():
            self.tree.delete(iid)
        self.var_search.set("")
        self.var_status_filter.set("全部文件")
        self.var_type_filter.set("全部类型")
        self.combo_type.configure(values=("全部类型",))
        self.var_preview_summary.set("尚未扫描文件")
        self._set_filter_controls_enabled(False)
        self.btn_generate.configure(state="disabled")

    def _set_filter_controls_enabled(self, enabled: bool) -> None:
        state_entry = "normal" if enabled else "disabled"
        state_combo = "readonly" if enabled else "disabled"
        self.entry_search.configure(state=state_entry)
        self.combo_status.configure(state=state_combo)
        self.combo_type.configure(state=state_combo)
        self.btn_select_all.configure(state=state_entry)
        self.btn_deselect_all.configure(state=state_entry)

    def _apply_filters(self) -> None:
        self._search_after_id = None
        if self._current_scan is None:
            return

        keyword = self.var_search.get().strip().lower()
        status_filter = self.var_status_filter.get()
        type_filter = self.var_type_filter.get()

        filtered: list[FileEntry] = []
        for entry in self._current_scan.files:
            if keyword and (
                keyword not in entry.rel_path.lower()
                and keyword not in entry.name.lower()
            ):
                continue
            if status_filter == "已选中" and entry.rel_path not in self._selected_paths:
                continue
            if status_filter == "未选中" and entry.rel_path in self._selected_paths:
                continue
            if status_filter == "敏感文件" and not entry.is_sensitive:
                continue
            if type_filter != "全部类型" and entry.file_type != type_filter:
                continue
            filtered.append(entry)

        self._filtered_entries = filtered
        self._render_tree_rows()
        self._update_preview_summary()

    def _render_tree_rows(self) -> None:
        self._entry_by_iid.clear()
        for iid in self.tree.get_children():
            self.tree.delete(iid)

        display_slice = self._filtered_entries[:MAX_DISPLAY_ROWS]
        for idx, entry in enumerate(display_slice):
            iid = f"row_{idx}"
            self._entry_by_iid[iid] = entry
            is_checked = entry.rel_path in self._selected_paths
            check_mark = "☑" if is_checked else "☐"
            status_text = "⚠ 敏感文件" if entry.is_sensitive else "正常"
            tags = ("sensitive",) if entry.is_sensitive else ()

            self.tree.insert(
                "",
                "end",
                iid=iid,
                values=(
                    idx + 1,
                    check_mark,
                    entry.rel_path,
                    entry.name,
                    _format_size(entry.size),
                    entry.file_type,
                    status_text,
                ),
                tags=tags,
            )

    def _update_preview_summary(self) -> None:
        if self._current_scan is None:
            self.var_preview_summary.set("尚未扫描文件")
            return
        total = len(self._current_scan.files)
        included = len(self._selected_paths)
        sensitive = sum(1 for f in self._current_scan.files if f.is_sensitive)
        matched = len(self._filtered_entries)

        parts = [
            f"共扫描 {total:,} 个文件",
            f"已选 {included:,} 个",
            f"敏感 {sensitive:,} 个",
            f"当前筛选 {matched:,} 个",
        ]
        if matched > MAX_DISPLAY_ROWS:
            parts.append(f"（表格仅显示前 {MAX_DISPLAY_ROWS:,} 条，请使用搜索缩小范围）")
        if self._scan_truncated:
            parts.append("【未完整扫描：已达上限】")

        self.var_preview_summary.set(" | ".join(parts))
        if not self._is_running:
            self.btn_generate.configure(state="normal" if included > 0 else "disabled")

    def _on_tree_click(self, event: tk.Event[ttk.Treeview]) -> None:
        if self._is_running:
            return
        iid = self.tree.identify_row(event.y)
        if not iid or iid not in self._entry_by_iid:
            return
        entry = self._entry_by_iid[iid]

        if entry.rel_path in self._selected_paths:
            self._selected_paths.remove(entry.rel_path)
            self.tree.set(iid, "include", "☐")
        else:
            if entry.is_sensitive:
                confirm = messagebox.askyesno(
                    "敏感文件确认",
                    f"检测到可能包含密钥或敏感信息的文件：\n{entry.rel_path}\n\n"
                    "默认已排除该文件。确定要手动勾选并导出吗？",
                    icon="warning",
                )
                if not confirm:
                    return
            self._selected_paths.add(entry.rel_path)
            self.tree.set(iid, "include", "☑")

        self._update_preview_summary()

    def _select_filtered_safe(self) -> None:
        if self._is_running or self._current_scan is None:
            return
        for entry in self._filtered_entries:
            if not entry.is_sensitive:
                self._selected_paths.add(entry.rel_path)
        self._render_tree_rows()
        self._update_preview_summary()

    def _deselect_filtered(self) -> None:
        if self._is_running or self._current_scan is None:
            return
        for entry in self._filtered_entries:
            self._selected_paths.discard(entry.rel_path)
        self._render_tree_rows()
        self._update_preview_summary()

    def _parse_ignore_dirs(self) -> set[str]:
        raw = self.var_ignore_dirs.get().replace("，", ",")
        return {item.strip() for item in raw.split(",") if item.strip()}

    # ---------- [v0.5] 配置持久化 ----------
    def _save_current_config(self) -> None:
        try:
            max_chars = int(self.var_max_chars.get().strip())
            if max_chars <= 0:
                max_chars = self._config.max_chars
        except ValueError:
            max_chars = self._config.max_chars

        self._config.last_project_dir = self.var_project_dir.get().strip()
        self._config.last_output_dir = self.var_output_dir.get().strip()
        self._config.max_chars = max_chars
        self._config.ignore_dirs = sorted(self._parse_ignore_dirs())
        try:
            save_config(self._config)
        except OSError:
            pass

    def _on_close(self) -> None:
        self._save_current_config()
        self.root.destroy()

    def _build_menu(self) -> None:
        menubar = tk.Menu(self.root)
        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(
            label="快速上手与示例",
            command=lambda: show_onboarding_dialog(self.root, first_time=False),
        )
        help_menu.add_command(
            label="支持格式与常见问题",
            command=lambda: show_help_dialog(self.root),
        )
        help_menu.add_separator()
        help_menu.add_command(
            label="检查更新...", command=self._start_update_check
        )
        help_menu.add_separator()
        help_menu.add_command(
            label="项目主页（GitHub）", command=lambda: webbrowser.open(REPO_URL)
        )
        help_menu.add_command(
            label="Releases 下载页", command=lambda: webbrowser.open(RELEASES_URL)
        )
        help_menu.add_command(
            label="问题反馈（Issues）", command=lambda: webbrowser.open(ISSUES_URL)
        )
        help_menu.add_separator()
        help_menu.add_command(
            label="关于 Scribefold",
            command=lambda: show_about_dialog(self.root, __version__),
        )
        menubar.add_cascade(label="帮助", menu=help_menu)
        self.root.config(menu=menubar)

    def _show_first_time_onboarding(self) -> None:
        dont_show_again = show_onboarding_dialog(self.root, first_time=True)
        self._config.onboarding_shown = dont_show_again
        self._save_current_config()

    def _start_update_check(self) -> None:
        self.var_status.set("正在检查更新...")

        def worker() -> None:
            res = check_for_updates(__version__)
            self.root.after(0, lambda: self._handle_update_result(res))

        threading.Thread(target=worker, daemon=True).start()

    def _handle_update_result(self, res: UpdateCheckResult) -> None:
        if not res.ok:
            self.var_status.set("检查更新失败（不影响本地使用）")
            messagebox.showwarning("检查更新", res.error)
            return
        if res.has_update:
            self.var_status.set(f"发现新版本：v{res.latest_version}")
            open_page = messagebox.askyesno(
                "发现新版本",
                f"当前版本：v{__version__}\n最新版本：v{res.latest_version}\n\n"
                "是否打开 GitHub Releases 页面查看并下载？",
            )
            if open_page:
                webbrowser.open(res.release_url)
        else:
            self.var_status.set(f"当前已是最新版本（v{__version__}）")
            messagebox.showinfo(
                "检查更新", f"当前已是最新版本（v{__version__}）。"
            )

    def _set_running_ui(self, running: bool) -> None:
        self._is_running = running
        self.btn_scan.configure(state="disabled" if running else "normal")
        self.btn_cancel.configure(state="normal" if running else "disabled")
        if running:
            self.btn_generate.configure(state="disabled")
            self._set_filter_controls_enabled(False)
            self.btn_open_output.configure(state="disabled")
        else:
            has_scan = self._current_scan is not None
            self._set_filter_controls_enabled(has_scan)
            self.btn_generate.configure(
                state="normal" if (has_scan and len(self._selected_paths) > 0) else "disabled"
            )
            if self._last_output_dir and self._last_output_dir.exists():
                self.btn_open_output.configure(state="normal")

    def _cancel_task(self) -> None:
        if self._is_running and self._cancel_event is not None:
            self._cancel_event.set()
            self.btn_cancel.configure(state="disabled")
            self.var_status.set("正在取消任务，请稍候...")
            self._append_log("用户请求取消当前任务...")

    # ---------- Step 1: Scan Preview ----------
    def _start_scan(self) -> None:
        if self._is_running:
            return

        project_str = self.var_project_dir.get().strip()
        if not project_str:
            messagebox.showerror("参数错误", "请先选择项目目录。")
            return

        project_path = Path(project_str)
        if not project_path.exists() or not project_path.is_dir():
            messagebox.showerror("参数错误", f"项目目录不存在或不是有效目录：\n{project_path}")
            return

        if _is_large_scope_dir(project_path):
            proceed = messagebox.askyesno(
                "扫描范围较大",
                f"当前选择的目录范围较大：\n{project_path}\n\n"
                "该目录可能包含大量文件，扫描时间可能较长。建议选择具体的项目目录，"
                "而不是整个磁盘或用户主目录。\n\n"
                "扫描过程不会阻塞界面，你可以随时取消。是否继续扫描？",
                icon="warning",
            )
            if not proceed:
                return

        # [v0.5] 参数校验通过后保存配置
        self._save_current_config()

        output_str = self.var_output_dir.get().strip()
        exclude_paths: list[Path] = [Path(output_str)] if output_str else []
        ignore_dirs = self._parse_ignore_dirs()

        self._clear_preview()
        self._clear_log()
        self._cancel_event = threading.Event()
        self._is_scanning = True
        self._scan_start_time = time.monotonic()
        self._scan_found = 0
        self._scan_ignored = 0
        self._set_running_ui(True)
        self.var_status.set("正在扫描... 已发现 0 个文件 | 已忽略 0 项 | 已耗时 00:00")
        self._append_log(f"开始扫描项目目录：{project_path}")

        worker = threading.Thread(
            target=self._run_scan_worker,
            args=(project_path, ignore_dirs, exclude_paths, self._cancel_event),
            daemon=True,
        )
        worker.start()
        self.root.after(100, self._poll_queue)

    def _run_scan_worker(
        self,
        project_path: Path,
        ignore_dirs: set[str],
        exclude_paths: list[Path],
        cancel_event: threading.Event,
    ) -> None:
        def on_scan_progress(found: int, ignored: int) -> None:
            self._queue.put(("scan_progress", (found, ignored)))

        try:
            scan = scan_project(
                project_path,
                ignore_dirs=ignore_dirs,
                exclude_paths=exclude_paths,
                max_files=DEFAULT_MAX_SCAN_FILES,
                on_progress=on_scan_progress,
                cancel_event=cancel_event,
            )
            self._queue.put(("scan_done", scan))
        except ScanLimitExceededError as exc:
            self._queue.put(("scan_limit", exc))
        except TaskCancelledError:
            self._queue.put(("cancelled", "扫描已取消"))
        except Exception as exc:  # noqa: BLE001
            self._queue.put(("error", str(exc)))

    # ---------- Step 2: Export Confirmed Files ----------
    def _start_export(self) -> None:
        if self._is_running or self._current_scan is None:
            return

        output_str = self.var_output_dir.get().strip()
        if not output_str:
            messagebox.showerror("参数错误", "请先选择或填写输出目录。")
            return

        try:
            max_chars = int(self.var_max_chars.get().strip())
            if max_chars <= 0:
                raise ValueError("must be positive")
        except ValueError:
            messagebox.showerror("参数错误", "单卷最大字符数必须是大于 0 的整数。")
            return

        selected_entries = [
            entry
            for entry in self._current_scan.files
            if entry.rel_path in self._selected_paths
        ]
        if not selected_entries:
            messagebox.showwarning("未选择文件", "请至少勾选一个要导出的文件。")
            return

        # [v0.5] 参数校验通过后保存配置
        self._save_current_config()

        output_path = Path(output_str)
        self._processed_count = 0
        self._is_scanning = False
        self._cancel_event = threading.Event()
        self._set_running_ui(True)
        self.var_status.set("正在读取...")
        self._append_log("-" * 50)
        self._append_log(
            f"开始生成：已选 {len(selected_entries)} 个文件，单卷上限 {max_chars:,} 字符"
        )

        worker = threading.Thread(
            target=self._run_export_worker,
            args=(
                self._current_scan,
                selected_entries,
                output_path,
                max_chars,
                self._cancel_event,
            ),
            daemon=True,
        )
        worker.start()
        self.root.after(100, self._poll_queue)

    def _run_export_worker(
        self,
        scan: ScanResult,
        selected_entries: list[FileEntry],
        output_path: Path,
        max_chars: int,
        cancel_event: threading.Event,
    ) -> None:
        def on_progress(msg: str) -> None:
            self._queue.put(("progress", msg))

        has_confirmed_sensitive = any(entry.is_sensitive for entry in selected_entries)
        try:
            result = export_scanned_files(
                scan,
                selected_entries,
                output_path,
                max_chars=max_chars,
                allow_sensitive=has_confirmed_sensitive,
                on_progress=on_progress,
                cancel_event=cancel_event,
            )
            self._queue.put(("export_done", (output_path, result)))
        except TaskCancelledError:
            self._queue.put(("cancelled", "生成已取消，已自动清理未完成的临时文件"))
        except Exception as exc:  # noqa: BLE001
            self._queue.put(("error", str(exc)))

    # ---------- Queue Polling ----------
    def _poll_queue(self) -> None:
        try:
            while True:
                kind, payload = self._queue.get_nowait()
                if kind == "scan_progress":
                    found, ignored = payload  # type: ignore[misc]
                    self._scan_found = int(found)
                    self._scan_ignored = int(ignored)

                elif kind == "progress":
                    msg = str(payload)
                    self._append_log(msg)
                    if msg.startswith("正在读取："):
                        self._processed_count += 1
                        self.var_status.set(
                            f"正在读取（已处理 {self._processed_count} 个）..."
                        )
                    elif msg.startswith("正在生成"):
                        self.var_status.set("正在生成...")

                elif kind == "scan_done":
                    self._is_scanning = False
                    assert isinstance(payload, ScanResult)
                    self._load_scan_result(payload, truncated=False)
                    return

                elif kind == "scan_limit":
                    self._is_scanning = False
                    assert isinstance(payload, ScanLimitExceededError)
                    self._handle_scan_limit(payload)
                    return

                elif kind == "export_done":
                    output_path, result = payload  # type: ignore[misc]
                    assert isinstance(result, GenerateResult)
                    self._handle_export_done(output_path, result)
                    return

                elif kind == "cancelled":
                    self._is_scanning = False
                    self._handle_cancelled(str(payload))
                    return

                elif kind == "error":
                    self._is_scanning = False
                    self._handle_error(str(payload))
                    return
        except queue.Empty:
            pass

        if self._is_running:
            if self._is_scanning:
                elapsed = _format_elapsed(time.monotonic() - self._scan_start_time)
                self.var_status.set(
                    f"正在扫描... 已发现 {self._scan_found:,} 个文件 | "
                    f"已忽略 {self._scan_ignored:,} 项 | 已耗时 {elapsed}"
                )
            self.root.after(100, self._poll_queue)

    def _load_scan_result(self, scan: ScanResult, *, truncated: bool) -> None:
        self._current_scan = scan
        self._scan_truncated = truncated
        self._selected_paths = {
            entry.rel_path for entry in scan.files if not entry.is_sensitive
        }

        types = sorted({entry.file_type for entry in scan.files})
        self.combo_type.configure(values=("全部类型", *types))
        self.var_type_filter.set("全部类型")
        self.var_status_filter.set("全部文件")
        self.var_search.set("")

        self._set_running_ui(False)
        self._apply_filters()

        elapsed = _format_elapsed(time.monotonic() - self._scan_start_time)
        if truncated:
            self.var_status.set(
                f"已暂停（达上限）：仅加载前 {len(scan.files):,} 个文件，耗时 {elapsed}"
            )
            self._append_log(
                f"[已达上限] 仅加载前 {len(scan.files):,} 个候选文件（已忽略 {scan.ignored_count:,} 项，耗时 {elapsed}）。"
            )
        else:
            self.var_status.set(
                f"扫描完成（耗时 {elapsed}）：请确认清单后点击「2. 开始生成」"
            )
            self._append_log(
                f"扫描完成：发现 {len(scan.files):,} 个候选文件，忽略 {scan.ignored_count:,} 项，耗时 {elapsed}。"
            )

        if scan.issues:
            self._append_log("扫描阶段异常记录：")
            for issue in scan.issues[:50]:
                self._append_log(f"  - [{issue.kind}] {issue.rel_path}：{issue.reason}")
            if len(scan.issues) > 50:
                self._append_log(f"  ... 其余 {len(scan.issues) - 50} 条异常已省略")

    def _handle_scan_limit(self, exc: ScanLimitExceededError) -> None:
        self._set_running_ui(False)
        self.var_status.set(f"已暂停：候选文件数已达安全上限（{exc.limit:,} 个）")
        self._append_log(f"[上限暂停] {exc}")

        view_partial = messagebox.askyesno(
            "已达到扫描安全上限",
            f"当前目录的候选文件数量已达到安全上限（{exc.limit:,} 个），扫描已暂停。\n\n"
            "建议缩小选择的目录范围，或在「忽略目录」中添加无关文件夹后重新扫描。\n\n"
            f"是否仍要查看已扫描到的前 {len(exc.partial_result.files):,} 个文件？",
            icon="warning",
        )
        if view_partial:
            self._load_scan_result(exc.partial_result, truncated=True)

    def _handle_export_done(self, output_path: Path, result: GenerateResult) -> None:
        self._last_output_dir = output_path.resolve()
        self._set_running_ui(False)

        stats = result.stats
        self.var_status.set(
            f"已完成：共导出 {stats.included_files} 个文件，生成 {len(result.volumes)} 卷"
        )
        self._append_log("-" * 50)
        self._append_log(
            f"已导出：{stats.included_files} | 跳过二进制：{stats.skipped_binary} | "
            f"读取失败：{stats.skipped_read_error} | 排除敏感文件：{stats.skipped_sensitive}"
        )
        if stats.oversized_files:
            self._append_log(
                f"提示：以下单文件超过单卷字符上限，已完整保留在独立卷中："
                f"{', '.join(stats.oversized_files)}"
            )
        if stats.issues:
            self._append_log("以下文件已跳过或存在异常：")
            for issue in stats.issues:
                self._append_log(f"  - [{issue.kind}] {issue.rel_path}：{issue.reason}")
        self._append_log(f"输出目录：{self._last_output_dir}")
        for path in result.written_paths:
            self._append_log(f"  - {path.name}")

        messagebox.showinfo(
            "生成完成",
            f"已成功生成 {len(result.volumes)} 个 Markdown 文件，共整理 {stats.included_files} 个文件。\n\n"
            f"输出目录：\n{self._last_output_dir}",
        )

    def _handle_cancelled(self, message: str) -> None:
        self._set_running_ui(False)
        self.var_status.set("已取消")
        self._append_log(f"[已取消] {message}")

    def _handle_error(self, error_message: str) -> None:
        self._set_running_ui(False)
        self.var_status.set("发生错误")
        self._append_log(f"[错误] {error_message}")
        messagebox.showerror("处理失败", f"处理过程中发生错误：\n{error_message}")


def run_gui() -> None:
    """Launch the Scribefold desktop GUI."""
    try:
        from ctypes import windll

        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

    dnd_enabled = False
    try:
        from tkinterdnd2 import TkinterDnD  # type: ignore[import-not-found]

        root = TkinterDnD.Tk()
        dnd_enabled = True
    except Exception:
        root = tk.Tk()

    ScribefoldApp(root, dnd_enabled=dnd_enabled)
    root.mainloop()