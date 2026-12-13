"""Scribefold (折简) v0.3 desktop GUI with preview, sensitive guard, and cancel."""

from __future__ import annotations

import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk

from .core import (
    DEFAULT_IGNORE_DIRS,
    DEFAULT_MAX_CHARS,
    FileEntry,
    GenerateResult,
    ScanResult,
    TaskCancelledError,
    export_scanned_files,
    scan_project,
)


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


class ScribefoldApp:
    """Single-window GUI for Scribefold v0.3."""

    def __init__(self, root: tk.Tk, *, dnd_enabled: bool = False) -> None:
        self.root = root
        self._dnd_enabled = dnd_enabled
        self.root.title("Scribefold · 折简 — 本地代码整理工具")
        self.root.geometry("920x700")
        self.root.minsize(780, 600)

        self._apply_theme()

        self._queue: queue.Queue[tuple[str, object]] = queue.Queue()
        self._is_running = False
        self._cancel_event: threading.Event | None = None
        self._last_output_dir: Path | None = None
        self._processed_count = 0

        # Preview state
        self._current_scan: ScanResult | None = None
        self._entry_by_iid: dict[str, FileEntry] = {}
        self._selected_iids: set[str] = set()

        self.var_project_dir = tk.StringVar()
        self.var_output_dir = tk.StringVar()
        self.var_max_chars = tk.StringVar(value=str(DEFAULT_MAX_CHARS))
        self.var_ignore_dirs = tk.StringVar(
            value=", ".join(sorted(DEFAULT_IGNORE_DIRS))
        )
        self.var_status = tk.StringVar(value="等待开始：请选择本地项目目录并点击「扫描预览」")
        self.var_preview_summary = tk.StringVar(value="尚未扫描文件")

        self._build_ui()
        if self._dnd_enabled:
            self._bind_drag_and_drop()

    def _apply_theme(self) -> None:
        try:
            import sv_ttk  # type: ignore[import-not-found]

            sv_ttk.set_theme("light")
        except ImportError:
            pass

    def _build_ui(self) -> None:
        container = ttk.Frame(self.root, padding=14)
        container.pack(fill="both", expand=True)
        container.columnconfigure(1, weight=1)
        container.rowconfigure(6, weight=3)
        container.rowconfigure(8, weight=2)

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

        ttk.Label(
            action_frame,
            text="本地处理，不上传文件",
        ).pack(side="right")

        # Row 5: Preview toolbar
        preview_bar = ttk.Frame(container)
        preview_bar.grid(row=5, column=0, columnspan=3, sticky="ew", pady=(4, 2))
        ttk.Label(preview_bar, textvariable=self.var_preview_summary).pack(side="left")

        self.btn_select_all = ttk.Button(
            preview_bar,
            text="全选（不含敏感）",
            command=self._select_all_safe,
            state="disabled",
        )
        self.btn_select_all.pack(side="right", padx=(6, 0))

        self.btn_deselect_all = ttk.Button(
            preview_bar,
            text="全不选",
            command=self._deselect_all,
            state="disabled",
        )
        self.btn_deselect_all.pack(side="right")

        # Row 6: Preview Treeview
        tree_frame = ttk.Frame(container)
        tree_frame.grid(row=6, column=0, columnspan=3, sticky="nsew", pady=(2, 6))
        tree_frame.columnconfigure(0, weight=1)
        tree_frame.rowconfigure(0, weight=1)

        columns = ("include", "rel_path", "name", "size", "file_type", "status")
        self.tree = ttk.Treeview(
            tree_frame, columns=columns, show="headings", selectmode="browse"
        )
        self.tree.heading("include", text="纳入")
        self.tree.heading("rel_path", text="相对路径")
        self.tree.heading("name", text="文件名")
        self.tree.heading("size", text="大小")
        self.tree.heading("file_type", text="类型")
        self.tree.heading("status", text="状态")

        self.tree.column("include", width=55, anchor="center", stretch=False)
        self.tree.column("rel_path", width=340, anchor="w")
        self.tree.column("name", width=150, anchor="w")
        self.tree.column("size", width=85, anchor="e", stretch=False)
        self.tree.column("file_type", width=85, anchor="center", stretch=False)
        self.tree.column("status", width=110, anchor="center", stretch=False)

        self.tree.tag_configure("sensitive", foreground="#B45309")
        self.tree.bind("<ButtonRelease-1>", self._on_tree_click)

        y_scroll = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=y_scroll.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        y_scroll.grid(row=0, column=1, sticky="ns")

        # Row 7: Status bar
        status_frame = ttk.Frame(container)
        status_frame.grid(row=7, column=0, columnspan=3, sticky="ew", pady=(2, 4))
        ttk.Label(status_frame, textvariable=self.var_status).pack(side="left")

        # Row 8: Log area
        self.log_text = scrolledtext.ScrolledText(
            container,
            height=9,
            state="disabled",
            wrap="word",
            font=("Consolas", 9),
        )
        self.log_text.grid(row=8, column=0, columnspan=3, sticky="nsew")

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

    def _set_project_dir(self, project_path: Path) -> None:
        self.var_project_dir.set(str(project_path))
        if not self.var_output_dir.get().strip():
            default_out = project_path.parent / f"{project_path.name}_scribefold"
            self.var_output_dir.set(str(default_out))
        self._clear_preview()
        self.var_status.set("等待开始：请点击「1. 扫描预览」查看将要纳入的文件")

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
        self._current_scan = None
        self._entry_by_iid.clear()
        self._selected_iids.clear()
        for iid in self.tree.get_children():
            self.tree.delete(iid)
        self.var_preview_summary.set("尚未扫描文件")
        self.btn_generate.configure(state="disabled")
        self.btn_select_all.configure(state="disabled")
        self.btn_deselect_all.configure(state="disabled")

    def _update_preview_summary(self) -> None:
        if self._current_scan is None:
            self.var_preview_summary.set("尚未扫描文件")
            return
        total = len(self._current_scan.files)
        included = len(self._selected_iids)
        sensitive = sum(1 for f in self._current_scan.files if f.is_sensitive)
        self.var_preview_summary.set(
            f"共扫描 {total} 个文件 | 预计纳入 {included} 个 | 敏感文件 {sensitive} 个（默认排除）"
        )
        if not self._is_running:
            self.btn_generate.configure(state="normal" if included > 0 else "disabled")

    def _on_tree_click(self, event: tk.Event[ttk.Treeview]) -> None:
        if self._is_running:
            return
        iid = self.tree.identify_row(event.y)
        if not iid or iid not in self._entry_by_iid:
            return
        entry = self._entry_by_iid[iid]

        if iid in self._selected_iids:
            self._selected_iids.remove(iid)
            self.tree.set(iid, "include", "☐")
        else:
            if entry.is_sensitive:
                confirm = messagebox.askyesno(
                    "敏感文件确认",
                    f"检测到可能包含密钥或敏感信息的文件：\n{entry.rel_path}\n\n"
                    "默认已排除该文件。确定要手动将其纳入导出吗？",
                    icon="warning",
                )
                if not confirm:
                    return
            self._selected_iids.add(iid)
            self.tree.set(iid, "include", "☑")

        self._update_preview_summary()

    def _select_all_safe(self) -> None:
        if self._is_running or self._current_scan is None:
            return
        for iid, entry in self._entry_by_iid.items():
            if not entry.is_sensitive:
                self._selected_iids.add(iid)
                self.tree.set(iid, "include", "☑")
        self._update_preview_summary()

    def _deselect_all(self) -> None:
        if self._is_running or self._current_scan is None:
            return
        self._selected_iids.clear()
        for iid in self._entry_by_iid:
            self.tree.set(iid, "include", "☐")
        self._update_preview_summary()

    def _parse_ignore_dirs(self) -> set[str]:
        raw = self.var_ignore_dirs.get().replace("，", ",")
        return {item.strip() for item in raw.split(",") if item.strip()}

    def _set_running_ui(self, running: bool) -> None:
        self._is_running = running
        self.btn_scan.configure(state="disabled" if running else "normal")
        self.btn_cancel.configure(state="normal" if running else "disabled")
        if running:
            self.btn_generate.configure(state="disabled")
            self.btn_select_all.configure(state="disabled")
            self.btn_deselect_all.configure(state="disabled")
            self.btn_open_output.configure(state="disabled")
        else:
            has_scan = self._current_scan is not None
            self.btn_select_all.configure(state="normal" if has_scan else "disabled")
            self.btn_deselect_all.configure(state="normal" if has_scan else "disabled")
            self.btn_generate.configure(
                state="normal" if (has_scan and len(self._selected_iids) > 0) else "disabled"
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

        output_str = self.var_output_dir.get().strip()
        exclude_paths: list[Path] = [Path(output_str)] if output_str else []
        ignore_dirs = self._parse_ignore_dirs()

        self._clear_preview()
        self._clear_log()
        self._cancel_event = threading.Event()
        self._set_running_ui(True)
        self.var_status.set("正在扫描...")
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
        try:
            scan = scan_project(
                project_path,
                ignore_dirs=ignore_dirs,
                exclude_paths=exclude_paths,
                cancel_event=cancel_event,
            )
            self._queue.put(("scan_done", scan))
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
            for iid, entry in self._entry_by_iid.items()
            if iid in self._selected_iids
        ]
        if not selected_entries:
            messagebox.showwarning("未选择文件", "请至少勾选一个要纳入输出的文件。")
            return

        output_path = Path(output_str)
        self._processed_count = 0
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

        try:
            result = export_scanned_files(
                scan,
                selected_entries,
                output_path,
                max_chars=max_chars,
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
                if kind == "progress":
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
                    assert isinstance(payload, ScanResult)
                    self._handle_scan_done(payload)
                    return

                elif kind == "export_done":
                    output_path, result = payload  # type: ignore[misc]
                    assert isinstance(result, GenerateResult)
                    self._handle_export_done(output_path, result)
                    return

                elif kind == "cancelled":
                    self._handle_cancelled(str(payload))
                    return

                elif kind == "error":
                    self._handle_error(str(payload))
                    return
        except queue.Empty:
            pass

        if self._is_running:
            self.root.after(100, self._poll_queue)

    def _handle_scan_done(self, scan: ScanResult) -> None:
        self._current_scan = scan
        for idx, entry in enumerate(scan.files):
            iid = f"f_{idx}"
            self._entry_by_iid[iid] = entry
            if entry.is_sensitive:
                check_mark = "☐"
                status_text = "⚠ 敏感文件"
                tags = ("sensitive",)
            else:
                check_mark = "☑"
                status_text = "正常"
                tags = ()
                self._selected_iids.add(iid)

            self.tree.insert(
                "",
                "end",
                iid=iid,
                values=(
                    check_mark,
                    entry.rel_path,
                    entry.name,
                    _format_size(entry.size),
                    entry.file_type,
                    status_text,
                ),
                tags=tags,
            )

        self._set_running_ui(False)
        self._update_preview_summary()
        self.var_status.set("等待开始：请在上方清单确认文件后点击「2. 开始生成」")
        self._append_log(
            f"扫描完成：发现 {len(scan.files)} 个候选文件，忽略 {scan.ignored_count} 项。"
        )
        if scan.issues:
            self._append_log("扫描阶段异常记录：")
            for issue in scan.issues:
                self._append_log(f"  - [{issue.kind}] {issue.rel_path}：{issue.reason}")

    def _handle_export_done(self, output_path: Path, result: GenerateResult) -> None:
        self._last_output_dir = output_path.resolve()
        self._set_running_ui(False)

        stats = result.stats
        self.var_status.set(
            f"已完成：共纳入 {stats.included_files} 个文件，生成 {len(result.volumes)} 卷"
        )
        self._append_log("-" * 50)
        self._append_log(
            f"纳入：{stats.included_files} | 跳过二进制：{stats.skipped_binary} | "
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
            f"已成功生成 {len(result.volumes)} 个 Markdown 文件，共整理 {stats.included_files} 个源文件。\n\n"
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