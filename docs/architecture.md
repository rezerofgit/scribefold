# Scribefold 架构说明

本文档描述 Scribefold（折简）当前 **v0.3** 阶段的真实架构、处理流程与已知限制。尚未实现的规划功能（如多平台构建、CLI、持久化配置等）均明确标注为未实现。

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
| `scribefold/core.py` | 目录递归扫描、忽略规则过滤、敏感文件识别、文本安全读取与二进制检测、目录树构建、动态代码围栏计算、按字符数分卷、临时文件原子替换及 Markdown 文件写入 | 无（仅 Python 标准库） |
| `scribefold/gui.py` | 单窗口中文桌面界面、两步式扫描预览与确认生成、参数输入与校验、后台线程调度、敏感文件确认弹窗、任务取消、日志展示、可选拖拽及打开输出目录 | `sv-ttk`（可选，未安装时自动回退默认 ttk 主题）；`tkinterdnd2`（可选，未安装时禁用拖拽） |
| `scribefold/__main__.py` | 命令行包入口，调用 `run_gui()` 启动桌面程序 | 无 |
| `scribefold/__init__.py` | 集中导出 `core.py` 的默认常量、数据类（`FileEntry`、`ScanResult`、`MarkdownVolume`、`GenerateResult` 等）及主要函数 | 无 |

---

## 三、端到端处理流程

当前采用**两步式交互**（先扫描预览，再确认生成），完整链路如下：

```text
Step 1：扫描预览
GUI 参数校验（项目目录 / 忽略目录）
  ↓
后台线程调用 core.scan_project()（支持 cancel_event 取消）
  ↓
递归扫描目录 → 排除忽略规则与输出目录 → 标记敏感文件
  ↓
在 GUI Treeview 预览清单中展示，默认勾选常规文件、默认排除敏感文件

Step 2：确认生成
用户在预览清单中手动勾选/取消（勾选敏感文件需二次弹窗确认）
  ↓
后台线程调用 core.export_scanned_files()（复用 Step 1 的扫描结果）
  ↓
1. read_text_file()             校验 10 MB 字节上限 → NUL 二进制检测 → 解码 → 统一 LF
  ↓
2. build_directory_tree()       基于实际纳入文件生成 ASCII 目录树
  ↓
3. generate_markdown_volumes()  动态代码围栏 → 按字符数分卷 → 回填总卷数与本卷文件数
  ↓
4. 先写入临时文件（.scribefold_tmp_*），再逐个替换为最终 Markdown 文件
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
- 单卷输出命名为 `{project_name}_context.md`；多卷命名为 `{project_name}_context_part01.md`、`part02.md` 等，每卷均包含项目信息与完整目录树，多卷时额外标注本卷文件数。

### 4. GUI 与后台线程交互（`gui.py`）

- 启动时在 `run_gui()` 中尝试调用 Windows `SetProcessDpiAwareness(1)` 改善高 DPI 缩放清晰度，非 Windows 平台安全忽略。
- 点击"1. 扫描预览"或"2. 开始生成"后，GUI 禁用相应按钮并在 `threading.Thread(..., daemon=True)` 中执行 `scan_project()` 或 `export_scanned_files()`，避免阻塞 Tkinter 主线程。
- 后台线程不直接操作任何 Tkinter 控件，而是通过 `queue.Queue` 发送 `("progress", msg)`、`("scan_done", ...)`、`("export_done", ...)`、`("cancelled", ...)`、`("error", ...)` 消息；主线程通过 `root.after(100, self._poll_queue)` 定时轮询队列并更新状态栏与只读日志区。
- 任务完成后，日志区输出统计摘要、超限文件提示以及所有被跳过文件的原因（`stats.issues`），并启用"打开输出目录"按钮。

### 5. 敏感文件基础防护（`is_sensitive_file`）

- `core.py` 内置 `DEFAULT_SENSITIVE_PATTERNS`（`.env`、`.env.*`、`*.pem`、`*.key`、`*secret*`、`*credentials*`），扫描阶段基于文件名和相对路径做大小写不敏感匹配并标记 `is_sensitive=True`。
- GUI 预览清单中将敏感文件标为 `⚠ 敏感文件` 且默认不勾选；用户手动勾选时弹出二次确认窗口。
- 该机制属于基础文件名规则防护，不扫描文件内容，不宣称可识别所有密钥或敏感信息。

### 6. 任务取消与临时文件替换（`TaskCancelledError`）

- 扫描与生成均接收 `threading.Event` 作为取消信号，在遍历、读取、写入前周期性检查；取消后立即抛出 `TaskCancelledError` 停止后续处理。
- 导出阶段先将各卷写入同目录临时文件（`.scribefold_tmp_*`），全部写完后再逐个调用 `replace()` 替换为目标 `.md` 文件。若在替换前取消或出错，自动清理已登记的临时文件，不删除输出目录中已有的其他文件。
- GUI 支持可选的 `tkinterdnd2` 文件夹拖拽，未安装时自动回退为标准 `tk.Tk()`。

---

## 五、当前架构限制（v0.3）

1. **多卷替换非事务级原子性**：`export_scanned_files()` 通过 `temp_file.replace(final_file)` 逐卷替换，仅保证单个文件替换的原子性；若多卷替换中途失败，输出目录可能出现新旧分卷混杂。
2. **临时文件写入中断残留风险**：当前先执行 `write_text()` 再将临时文件加入待清理列表，若写入中途发生异常，该临时文件可能残留（计划于 v0.4 修复）。
3. **核心导出接口未强制敏感文件授权**：敏感文件二次确认目前位于 GUI 层，直接调用 `export_scanned_files()` 传入敏感文件条目时不会在核心层拦截（计划于 v0.4 补充显式授权参数）。
4. **手动编辑路径可能导致预览过期**：扫描完成后若用户直接在输入框修改项目路径或忽略目录（而非通过浏览按钮），旧预览清单不会自动清空（计划于 v0.4 修复）。
5. **重复导出旧分卷残留**：多次导出到同一目录且本次分卷数少于上次时，不会自动清理历史多余分卷。
6. **大文件体积检查存在极小竞态窗口**：`read_text_file()` 先 `stat()` 再 `read_bytes()`，极端情况下文件在检查后瞬间变大可能突破上限；后续可在 v1.0 改为有界读取。
7. **无持久化配置、CLI 与 GUI 自动化测试**：配置文件、多语言、CLI 模式留待 v1.0+；当前自动化测试仅覆盖 `core.py`。