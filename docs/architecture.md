# Scribefold 架构说明

本文档描述 Scribefold（折简）当前 **v0.2** 阶段的真实架构、处理流程与已知限制。尚未实现的规划功能（如文件预览、敏感文件保护、任务取消等）均明确标注为未实现。

---

## 一、项目目录结构

```text
scribefold/
├── docs/                  # 开发文档与架构决策记录（ADR）
├── scribefold/
│   ├── __init__.py        # 导出核心数据结构与公共函数
│   ├── __main__.py        # 包启动入口（python -m scribefold）
│   ├── core.py            # 核心处理逻辑（仅依赖 Python 标准库）
│   └── gui.py             # 基于 Tkinter 与 sv-ttk 的桌面 GUI
├── tests/
│   └── test_core.py       # core.py 核心逻辑单元测试（pytest）
├── LICENSE
├── README.md
└── requirements.txt       # 运行时依赖（当前仅包含 sv-ttk）
```

---

## 二、模块职责划分

当前采用**核心逻辑与界面解耦**的两层结构：

| 模块 | 职责 | 外部依赖 |
| --- | --- | --- |
| `scribefold/core.py` | 目录递归扫描、忽略规则过滤、文本安全读取与二进制检测、目录树构建、动态代码围栏计算、按字符数分卷及 Markdown 文件写入 | 无（仅 Python 标准库） |
| `scribefold/gui.py` | 单窗口中文桌面界面、参数输入与校验、后台线程调度、日志展示及打开输出目录 | `sv-ttk`（可选，未安装时自动回退默认 ttk 主题） |
| `scribefold/__main__.py` | 命令行包入口，调用 `run_gui()` 启动桌面程序 | 无 |
| `scribefold/__init__.py` | 集中导出 `core.py` 的默认常量、数据类（`FileEntry`、`ScanResult`、`MarkdownVolume`、`GenerateResult` 等）及主要函数 | 无 |

---

## 三、端到端处理流程

从用户点击"开始生成"到产出 Markdown 文件，完整链路如下：

```text
GUI 参数校验（项目目录 / 输出目录 / 最大字符数 / 忽略目录）
  ↓
启动后台守护线程调用 core.run_project_export()
  ↓
1. scan_project()      递归扫描目录，排除忽略目录、忽略文件/模式及输出目录自身
  ↓
2. read_text_file()    校验单文件字节上限 → 二进制 NUL 检测 → 编码解码 → 统一换行符为 LF
  ↓
3. build_directory_tree()   基于实际纳入的文件路径生成 ASCII 目录树
  ↓
4. generate_markdown_volumes()  动态计算代码围栏 → 按单卷最大字符数分组 → 回填总卷数与卷头
  ↓
5. 写入本地 UTF-8 Markdown 文件，并通过回调向 GUI 汇报进度与统计结果
```

---

## 四、核心机制说明

### 1. 文件扫描与过滤（`scan_project`）

- 使用 `os.walk(..., topdown=True, onerror=...)` 遍历目录，通过原地修改 `dirnames` 跳过被忽略目录，避免进入无关子树。
- 无法访问的目录不会中断扫描，而是记录为 `ScanIssue(kind="dir_error")`。
- 默认忽略规则集中定义在 `core.py` 中：
  - **默认忽略目录（`DEFAULT_IGNORE_DIRS`）**：`.git`、`.idea`、`.vscode`、`__pycache__`、`.pytest_cache`、`node_modules`、`target`、`build`、`dist`、`venv`、`.venv`。
  - **默认忽略文件与模式**：`.DS_Store`、`Thumbs.db`，以及 `*.min.js`、`*.min.css`、`*.lock`、`*.log`。
  - **默认忽略扩展名（`DEFAULT_IGNORE_EXTS`）**：常见图片、音视频、字体、压缩包、编译产物与二进制数据库后缀。
- **自包含防护**：`run_project_export()` 会将解析后的 `output_dir` 传入 `exclude_paths`，防止输出目录位于项目目录内时发生重复扫描。

### 2. 二进制检测与文本编码（`read_text_file`）

- **体积前置拦截**：在读取前检查 `stat().st_size`，默认上限 `DEFAULT_MAX_FILE_BYTES = 10 MB`。超过上限直接跳过并记录原因，防止超大文件导致内存暴涨。
- **二进制检测**：检查前 `8192` 字节（`BINARY_PROBE_BYTES`）中是否包含空字节 `\x00`；若包含则判定为二进制文件并跳过（`kind="binary"`）。
- **编码解码**：按 `utf-8-sig`（兼容 UTF-8 与 UTF-8 BOM）→ `gb18030` → `utf-16` → `latin-1` 顺序尝试解码；若均失败则使用 `utf-8` 替换模式兜底，当替换字符 `\ufffd` 超过阈值时跳过，避免乱码静默写入。
- **换行符归一化**：读取成功后统一将 `\r\n` 和 `\r` 转换为 `\n`。
- **完整保留**：`max_file_chars` 默认为 `None`，正常导出流程不会对源码内容做静默截断。

### 3. Markdown 生成与分卷机制（`generate_markdown_volumes`）

- **动态代码围栏（`fence_for_content`）**：扫描文件内容中最长连续反引号序列长度 `N`，使用 `max(3, N + 1)` 个反引号作为围栏，避免包含 Markdown 代码块的文件破坏外层结构。
- **语言标识（`detect_language`）**：依据扩展名映射表 `LANG_MAP` 自动填充代码围栏语言。
- **分卷口径**：
  - 统一使用 Python `len()` 统计字符数，卷头信息、目录树与文件块均计入单卷上限（默认 `DEFAULT_MAX_CHARS = 100_000`）。
  - 以完整文件为单位分卷，不拆分单个文件。
  - 若单个文件块本身超过单卷上限，允许其完整写入独立一卷，并在 `stats.oversized_files` 中记录提示。
- 单卷输出命名为 `{project_name}_context.md`；多卷命名为 `{project_name}_context_part01.md`、`part02.md` 等，每卷均包含项目信息与完整目录树。

### 4. GUI 与后台线程交互（`gui.py`）

- 启动时在 `run_gui()` 中尝试调用 Windows `SetProcessDpiAwareness(1)` 改善高 DPI 缩放清晰度，非 Windows 平台安全忽略。
- 点击"开始生成"后，GUI 禁用按钮并在 `threading.Thread(..., daemon=True)` 中执行 `run_project_export()`，避免阻塞 Tkinter 主线程。
- 后台线程不直接操作任何 Tkinter 控件，而是通过 `queue.Queue` 发送 `("progress", msg)`、`("done", ...)`、`("error", ...)` 消息；主线程通过 `root.after(100, self._poll_queue)` 定时轮询队列并更新状态栏与只读日志区。
- 任务完成后，日志区输出统计摘要、超限文件提示以及所有被跳过文件的原因（`stats.issues`），并启用"打开输出目录"按钮。

---

## 五、当前架构限制（v0.2）

1. **无生成前预览与手动勾选**：当前点击后直接执行全量扫描与导出，无法在生成前查看清单或排除单个文件（计划于 v0.3 实现）。
2. **无敏感文件专门防护**：尚未内置 `.env`、`*.pem`、`*.key` 等敏感文件的默认排除与告警机制（计划于 v0.3 实现）。
3. **不支持任务取消**：后台线程启动后需等待其自然结束或出错退出（计划于 v0.3 实现）。
4. **重复导出旧分卷残留**：多次导出到同一目录时，若本次分卷数少于上次，不会自动清理旧的 `partXX.md` 文件。
5. **大文件体积检查存在极小竞态窗口**：`read_text_file()` 先 `stat()` 再 `read_bytes()`，极端情况下文件在检查后瞬间变大可能突破上限；后续可在稳定性阶段改为有界读取。
6. **无持久化配置与 CLI 模式**：当前不支持 `.scribefold.json` 配置文件、多语言切换及独立命令行模式（计划于 v1.0+ 实现）。
7. **无 GUI 自动化测试**：当前自动化测试仅覆盖 `core.py`。