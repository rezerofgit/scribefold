"""Scribefold 引导、帮助与关于弹窗。"""

from __future__ import annotations

import tkinter as tk
from tkinter import scrolledtext, ttk
import webbrowser

from .updater import ISSUES_URL, RELEASES_URL, REPO_URL

SAMPLE_OUTPUT = '''# 项目上下文：demo_project（第 1/1 卷）

> 由 Scribefold（折简）在本地自动整理，包含 2 个文件。

## 目录结构
~~~text
demo_project/
├── README.md
└── src/
    └── main.py
~~~

## 文件内容

### `src/main.py`

~~~python
def main() -> None:
    print("Hello Scribefold")
~~~
'''

HELP_TEXT = """【快速开始】

1. 选择目录：点击「选择目录...」选择本地项目或文本资料文件夹。
2. 扫描预览：点击「1. 扫描预览」，可按关键词、状态或类型筛选并勾选文件。
3. 生成文档：点击「2. 开始生成」，将结果导出为结构化 Markdown 文件。

【当前支持与暂不支持的文件】

* 支持：常见代码文件（Python、Java、JS/TS、Vue、C/C++、Go、Rust 等）、
  Markdown、JSON、YAML、XML、SQL、TXT 等纯文本资料。
* 暂不支持：Word（DOCX）、Excel（XLSX）、PDF、图片、音视频及编译后的
  二进制文件（扫描或读取时会自动跳过）。

【常见问题】

1. 为什么有些文件默认未勾选？
   .env、*.pem、*.key、*secret* 等疑似敏感文件会默认排除，手动勾选需二次确认。
2. 为什么清空忽略目录后，有些系统目录仍未出现？
   $RECYCLE.BIN、System Volume Information 及符号链接、Socket 等非普通文件
   属于系统强制排除，始终生效。
3. 为什么提示达到 50,000 文件上限？
   为防止误选整个磁盘导致卡顿，默认安全上限为 50,000 个候选文件。
   建议缩小目录范围或补充忽略目录。
4. 生成的 Markdown 存在哪里？
   保存在界面「输出目录」指定的路径中，完成后可点击「打开输出目录」直接查看。
"""


def _center_dialog(dialog: tk.Toplevel, parent: tk.Misc, width: int, height: int) -> None:
    dialog.update_idletasks()
    final_w = max(width, dialog.winfo_reqwidth())
    final_h = max(height, dialog.winfo_reqheight())
    px = parent.winfo_rootx() + (parent.winfo_width() - final_w) // 2
    py = parent.winfo_rooty() + (parent.winfo_height() - final_h) // 2
    dialog.geometry(f"{final_w}x{final_h}+{max(px, 40)}+{max(py, 40)}")


def show_onboarding_dialog(parent: tk.Tk, *, first_time: bool = False) -> bool:
    """显示首次使用引导 / 快速上手窗口，返回是否不再自动显示。"""
    dlg = tk.Toplevel(parent)
    dlg.title("欢迎使用 Scribefold · 折简" if first_time else "快速上手与示例 — Scribefold")
    dlg.transient(parent)
    dlg.grab_set()
    dlg.minsize(580, 480)

    frame = ttk.Frame(dlg, padding=16)
    frame.pack(fill="both", expand=True)

    # 1. 先固定底部按钮栏（防止被中间的预览文本框挤出窗口）
    btn_bar = ttk.Frame(frame)
    btn_bar.pack(side="bottom", fill="x", pady=(10, 0))

    link_label = tk.Label(
        btn_bar,
        text="查看详细支持格式与常见问题 →",
        fg="#2563EB",
        bg="#F8FAFC",
        cursor="hand2",
        font=("Microsoft YaHei UI", 9, "underline"),
    )
    link_label.pack(side="left")
    link_label.bind("<Button-1>", lambda _e: show_help_dialog(dlg))

    btn_text = "开始使用" if first_time else "关闭"
    ttk.Button(
        btn_bar, text=btn_text, style="Accent.TButton", command=dlg.destroy, width=12
    ).pack(side="right")

    # 2. 紧贴按钮栏上方放勾选框（使用 tk.Checkbutton，Windows 下显示标准 ✓ 对号）
    var_dont_show = tk.BooleanVar(value=True)
    if first_time:
        tk.Checkbutton(
            frame,
            text="下次启动不再自动显示",
            variable=var_dont_show,
            bg="#F8FAFC",
            activebackground="#F8FAFC",
            fg="#0F172A",
            selectcolor="#FFFFFF",
            font=("Microsoft YaHei UI", 9),
            bd=0,
            highlightthickness=0,
        ).pack(side="bottom", anchor="w", pady=(8, 0))

    # 3. 顶部标题与说明
    ttk.Label(
        frame,
        text="Scribefold · 折简 — 把分散的资料，整理成 AI 能读懂的上下文",
        font=("Microsoft YaHei UI", 11, "bold"),
    ).pack(side="top", anchor="w")

    intro = (
        "Scribefold 是一款纯本地运行的代码与文本资料整理工具，不联网、不上传文件。\n"
        "支持：常见代码与可直接用记事本打开的文本文件（如 .txt、.md、.py、.java、.json、.yaml 等）。\n"
        "暂不支持：Word（.docx）、Excel（.xlsx）、PDF、图片等办公或二进制文件。\n\n"
        "三步开始使用：\n"
        "  1. 选择本地项目目录（输出目录会自动填充）\n"
        "  2. 点击「1. 扫描预览」，筛选并确认需要导出的文件（敏感文件默认排除）\n"
        "  3. 点击「2. 开始生成」，得到结构化的 Markdown 上下文文档"
    )
    ttk.Label(frame, text=intro, justify="left", wraplength=610).pack(
        side="top", anchor="w", pady=(10, 8)
    )

    ttk.Label(frame, text="输出示例预览：", font=("Microsoft YaHei UI", 9, "bold")).pack(
        side="top", anchor="w", pady=(4, 4)
    )

    # 4. 最后放中间自适应高度的示例预览框
    sample_box = scrolledtext.ScrolledText(
        frame, height=9, wrap="word", font=("Consolas", 9)
    )
    sample_box.insert("1.0", SAMPLE_OUTPUT)
    sample_box.configure(state="disabled")
    sample_box.pack(side="top", fill="both", expand=True)

    _center_dialog(dlg, parent, 660, 560)
    parent.wait_window(dlg)
    return var_dont_show.get()

def show_help_dialog(parent: tk.Misc) -> None:
    """显示支持格式与常见问题窗口。"""
    dlg = tk.Toplevel(parent)
    dlg.title("支持格式与常见问题 — Scribefold")
    dlg.transient(parent)
    dlg.grab_set()
    dlg.minsize(520, 380)

    frame = ttk.Frame(dlg, padding=14)
    frame.pack(fill="both", expand=True)

    text_box = scrolledtext.ScrolledText(
        frame, wrap="word", font=("Microsoft YaHei UI", 9)
    )
    text_box.insert("1.0", HELP_TEXT)
    text_box.configure(state="disabled")
    text_box.pack(fill="both", expand=True)

    btn_bar = ttk.Frame(frame)
    btn_bar.pack(fill="x", pady=(10, 0))
    ttk.Button(btn_bar, text="关闭", command=dlg.destroy, width=12).pack(side="right")

    _center_dialog(dlg, parent, 600, 440)
    parent.wait_window(dlg)


def show_about_dialog(parent: tk.Misc, version: str) -> None:
    """显示关于窗口。"""
    dlg = tk.Toplevel(parent)
    dlg.title("关于 Scribefold")
    dlg.transient(parent)
    dlg.grab_set()
    dlg.minsize(380, 220)

    frame = ttk.Frame(dlg, padding=18)
    frame.pack(fill="both", expand=True)

    ttk.Label(
        frame,
        text=f"Scribefold · 折简  v{version}",
        font=("Microsoft YaHei UI", 12, "bold"),
    ).pack(anchor="w")

    desc = (
        "Turn scattered files into AI-ready context.\n"
        "把分散的资料，整理成 AI 能读懂的上下文。\n\n"
        "许可协议：MIT License\n"
        "运行方式：纯本地处理，不上传任何本地文件"
    )
    ttk.Label(frame, text=desc, justify="left").pack(anchor="w", pady=(8, 12))

    link_bar = ttk.Frame(frame)
    link_bar.pack(fill="x", pady=(0, 12))
    ttk.Button(
        link_bar, text="项目主页", command=lambda: webbrowser.open(REPO_URL)
    ).pack(side="left")
    ttk.Button(
        link_bar, text="Releases", command=lambda: webbrowser.open(RELEASES_URL)
    ).pack(side="left", padx=(8, 0))
    ttk.Button(
        link_bar, text="问题反馈", command=lambda: webbrowser.open(ISSUES_URL)
    ).pack(side="left", padx=(8, 0))

    ttk.Button(frame, text="关闭", command=dlg.destroy, width=12).pack(side="right")
    _center_dialog(dlg, parent, 440, 270)