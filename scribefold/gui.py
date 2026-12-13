"""Scribefold (折简) v0.2 desktop GUI built with Tkinter and sv-ttk."""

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
    GenerateResult,
    run_project_export,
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


class ScribefoldApp:
    """Single-window GUI for Scribefold v0.2."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Scribefold · 折简 — 本地代码整理工具")
        self.root.geometry("780x600")
        self.root.minsize(680, 520)

        self._apply_theme()

        self._queue: queue.Queue[tuple[str, object]] = queue.Queue()
        self._is_running = False
        self._last_output_dir: Path | None = None
        self._processed_count = 0

        self.var_project_dir = tk.StringVar()
        self.var_output_dir = tk.StringVar()
        self.var_max_chars = tk.StringVar(value=str(DEFAULT_MAX_CHARS))
        self.var_ignore_dirs = tk.StringVar(
            value=", ".join(sorted(DEFAULT_IGNORE_DIRS))
        )
        self.var_status = tk.StringVar(value="等待开始：请选择本地项目目录")

        self._build_ui()

    def _apply_theme(self) -> None:
        try:
            import sv_ttk  # type: ignore[import-not-found]

            sv_ttk.set_theme("light")
        except ImportError:
            # Fall back cleanly to default ttk theme if sv-ttk is not installed
            pass

    def _build_ui(self) -> None:
        container = ttk.Frame(self.root, padding=14)
        container.pack(fill="both", expand=True)
        container.columnconfigure(1, weight=1)
        container.rowconfigure(6, weight=1)

        # Row 0: Project directory
        ttk.Label(container, text="项目目录：").grid(
            row=0, column=0, sticky="e", padx=(0, 8), pady=6
        )
        ttk.Entry(container, textvariable=self.var_project_dir).grid(
            row=0, column=1, sticky="ew", pady=6
        )
        ttk.Button(
            container, text="选择目录...", command=self._pick_project_dir, width=12
        ).grid(row=0, column=2, padx=(8, 0), pady=6)

        # Row 1: Output directory
        ttk.Label(container, text="输出目录：").grid(
            row=1, column=0, sticky="e", padx=(0, 8), pady=6
        )
        ttk.Entry(container, textvariable=self.var_output_dir).grid(
            row=1, column=1, sticky="ew", pady=6
        )
        ttk.Button(
            container, text="选择目录...", command=self._pick_output_dir, width=12
        ).grid(row=1, column=2, padx=(8, 0), pady=6)

        # Row 2: Max chars per volume
        ttk.Label(container, text="单卷最大字符数：").grid(
            row=2, column=0, sticky="e", padx=(0, 8), pady=6
        )
        chars_frame = ttk.Frame(container)
        chars_frame.grid(row=2, column=1, columnspan=2, sticky="w", pady=6)
        ttk.Entry(chars_frame, textvariable=self.var_max_chars, width=18).pack(
            side="left"
        )
        ttk.Label(
            chars_frame,
            text="（用于控制单份文档大小，避免超过 AI 输入限制）",
        ).pack(side="left", padx=(8, 0))

        # Row 3: Ignore dirs
        ttk.Label(container, text="忽略目录：").grid(
            row=3, column=0, sticky="e", padx=(0, 8), pady=6
        )
        ttk.Entry(container, textvariable=self.var_ignore_dirs).grid(
            row=3, column=1, columnspan=2, sticky="ew", pady=6
        )

        # Row 4: Action buttons
        action_frame = ttk.Frame(container)
        action_frame.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(10, 8))

        self.btn_start = ttk.Button(
            action_frame,
            text="开始生成",
            command=self._start_export,
            style="Accent.TButton",
            width=16,
        )
        self.btn_start.pack(side="left")

        self.btn_open_output = ttk.Button(
            action_frame,
            text="打开输出目录",
            command=self._open_last_output,
            state="disabled",
            width=14,
        )
        self.btn_open_output.pack(side="left", padx=(10, 0))

        ttk.Label(
            action_frame,
            text="所有文件均在本地处理，不会上传到任何服务器",
        ).pack(side="right")

        # Row 5: Status bar
        status_frame = ttk.Frame(container)
        status_frame.grid(row=5, column=0, columnspan=3, sticky="ew", pady=(2, 6))
        ttk.Label(status_frame, textvariable=self.var_status).pack(side="left")

        # Row 6: Log area
        self.log_text = scrolledtext.ScrolledText(
            container,
            height=18,
            state="disabled",
            wrap="word",
            font=("Consolas", 10),
        )
        self.log_text.grid(row=6, column=0, columnspan=3, sticky="nsew")

    def _pick_project_dir(self) -> None:
        selected = filedialog.askdirectory(title="选择本地项目根目录")
        if not selected:
            return
        project_path = Path(selected)
        self.var_project_dir.set(str(project_path))

        # Auto-fill a sensible output directory if empty
        if not self.var_output_dir.get().strip():
            default_out = project_path.parent / f"{project_path.name}_scribefold"
            self.var_output_dir.set(str(default_out))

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

    def _parse_ignore_dirs(self) -> set[str]:
        raw = self.var_ignore_dirs.get().replace("，", ",")
        return {item.strip() for item in raw.split(",") if item.strip()}

    def _start_export(self) -> None:
        if self._is_running:
            return

        project_str = self.var_project_dir.get().strip()
        output_str = self.var_output_dir.get().strip()

        if not project_str:
            messagebox.showerror("参数错误", "请先选择项目目录。")
            return

        project_path = Path(project_str)
        if not project_path.exists() or not project_path.is_dir():
            messagebox.showerror(
                "参数错误", f"项目目录不存在或不是有效目录：\n{project_path}"
            )
            return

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

        output_path = Path(output_str)
        ignore_dirs = self._parse_ignore_dirs()

        self._is_running = True
        self._processed_count = 0
        self._last_output_dir = None
        self.btn_start.configure(state="disabled")
        self.btn_open_output.configure(state="disabled")
        self._clear_log()
        self.var_status.set("正在处理中...")
        self._append_log(f"项目目录：{project_path}")
        self._append_log(f"输出目录：{output_path}")
        self._append_log(f"单卷最大字符数：{max_chars:,}")
        self._append_log(
            f"忽略目录：{', '.join(sorted(ignore_dirs)) if ignore_dirs else '(无)'}"
        )
        self._append_log("-" * 50)

        worker = threading.Thread(
            target=self._run_worker,
            args=(project_path, output_path, max_chars, ignore_dirs),
            daemon=True,
        )
        worker.start()
        self.root.after(100, self._poll_queue)

    def _run_worker(
        self,
        project_path: Path,
        output_path: Path,
        max_chars: int,
        ignore_dirs: set[str],
    ) -> None:
        def on_progress(msg: str) -> None:
            self._queue.put(("progress", msg))

        try:
            result = run_project_export(
                project_path,
                output_path,
                max_chars=max_chars,
                ignore_dirs=ignore_dirs,
                on_progress=on_progress,
            )
            self._queue.put(("done", (output_path, result)))
        except Exception as exc:  # noqa: BLE001
            self._queue.put(("error", str(exc)))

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
                            f"正在读取文件（已处理 {self._processed_count} 个）..."
                        )
                    elif msg.startswith("正在扫描"):
                        self.var_status.set("正在扫描项目目录...")
                    elif msg.startswith("正在生成"):
                        self.var_status.set("正在生成 Markdown 分卷...")

                elif kind == "done":
                    output_path, result = payload  # type: ignore[misc]
                    assert isinstance(result, GenerateResult)
                    self._handle_success(output_path, result)
                    return

                elif kind == "error":
                    self._handle_error(str(payload))
                    return
        except queue.Empty:
            pass

        if self._is_running:
            self.root.after(100, self._poll_queue)

    def _handle_success(self, output_path: Path, result: GenerateResult) -> None:
        self._is_running = False
        self._last_output_dir = output_path.resolve()
        self.btn_start.configure(state="normal")
        self.btn_open_output.configure(state="normal")

        stats = result.stats
        self.var_status.set(
            f"已完成：共纳入 {stats.included_files} 个文件，生成 {len(result.volumes)} 卷"
        )
        self._append_log("-" * 50)
        self._append_log(
            f"扫描文件：{stats.scanned_files} | 纳入：{stats.included_files} | "
            f"跳过二进制：{stats.skipped_binary} | 读取失败：{stats.skipped_read_error}"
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

    def _handle_error(self, error_message: str) -> None:
        self._is_running = False
        self.btn_start.configure(state="normal")
        self.var_status.set("发生错误，任务已终止")
        self._append_log(f"[错误] {error_message}")
        messagebox.showerror("生成失败", f"处理过程中发生错误：\n{error_message}")


def run_gui() -> None:
    try:
        from ctypes import windll

        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    root = tk.Tk()
    ScribefoldApp(root)
    root.mainloop()
