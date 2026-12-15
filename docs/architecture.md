# Scribefold 架构说明

本文档描述 Scribefold（折简）当前 **v0.5** 阶段的真实架构、处理流程与已知限制。尚未实现的规划功能（如多平台构建、CLI、中英文双语等）均明确标注为未实现。

---

## 一、项目目录结构

```text
scribefold/
├── docs/                  # 开发文档与架构决策记录（ADR）
├── scribefold/
│   ├── __init__.py        # 导出核心数据结构与公共函数（含 __version__）
│   ├── __main__.py        # 包启动入口（python -m scribefold）
│   ├── core.py            # 核心处理逻辑（仅依赖 Python 标准库）
│   ├── config.py          # 用户级 JSON 配置持久化（损坏时安全回退默认值）
│   ├── dialogs.py         # 首次引导、帮助/FAQ 与关于弹窗
│   ├── updater.py         # 手动检查更新（仅查询 GitHub Releases，断网降级）
│   └── gui.py             # 桌面 GUI（内置 clam 主题）
├── tests/
│   ├── test_core.py       # core.py 单元测试（pytest）
│   ├── test_config.py     # config.py 单元测试
│   └── test_updater.py    # updater.py 单元测试
├── main.py                # PyInstaller 打包入口
├── LICENSE
├── README.md
└── requirements.txt       # 运行时依赖（当前为空，零第三方必需依赖）
```

---

## 二、模块职责划分

当前采用**核心逻辑与界面解耦**的两层结构：

| 模块 | 职责 | 外部依赖 |
| --- | --- | --- |
| `scribefold/core.py` | 目录递归扫描、忽略规则过滤、敏感文件识别、文本安全读取与二进制检测、目录树构建、动态代码围栏计算、按字符数分卷、临时文件原子替换及 Markdown 文件写入 | 无（仅 Python 标准库） |
| `scribefold/config.py` | 用户级 JSON 配置持久化（保存最近项目路径、输出路径、分卷字符数、自定义忽略目录及引导标记；损坏时安全回退默认值） | 无 |
| `scribefold/dialogs.py` | 首次使用引导（含勾选框与示例输出）、支持格式与常见问题、关于弹窗 | 无 |
| `scribefold/updater.py` | 手动检查更新（仅查询 GitHub Releases API 获取版本号，断网降级不影响本地功能） | 无 |
| `scribefold/gui.py` | 单窗口中文桌面界面、两步式扫描预览与确认生成、参数输入与校验、后台线程调度、敏感文件确认弹窗、任务取消、日志展示、可选拖拽、打开输出目录、帮助菜单与检查更新 | 无（内置 `clam` 主题 + 自定义 `ttk.Style`）；`tkinterdnd2`（可选，未安装时禁用拖拽） |
| `scribefold/__main__.py` | 命令行包入口，调用 `run_gui()` 启动桌面程序 | 无 |
| `scribefold/__init__.py` | 维护唯一的 `__version__`，集中导出 `core.py` 的默认常量、数据类（`FileEntry`、`ScanResult`、`MarkdownVolume`、`GenerateResult` 等）及主要函数 | 无 |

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

### 1. 文件扫描与三层过滤（`scan_project`）

- 使用 `os.walk(..., topdown=True, onerror=..., followlinks=False)` 遍历目录，避免跟随目录符号链接造成循环。
- **系统强制排除（不可关闭）**：`SYSTEM_FORCED_IGNORE_DIRS`（`$RECYCLE.BIN`、`System Volume Information`、`Config.Msi`、`Recovery`，大小写不敏感）始终生效；对文件使用 `lstat()` 检查，跳过符号链接及非普通文件（如 Socket、FIFO、设备文件）。
- **默认忽略与用户自定义**：`DEFAULT_IGNORE_DIRS`（用户可在 GUI 调整）、`DEFAULT_IGNORE_FILES`、`DEFAULT_IGNORE_PATTERNS`、`DEFAULT_IGNORE_EXTS`，并自动排除输出目录自身。
- **安全上限与进度回调**：默认候选文件上限 `DEFAULT_MAX_SCAN_FILES = 50_000`，触发时抛出 `ScanLimitExceededError` 并携带已扫描的部分结果，由 GUI 弹窗提示并允许用户选择查看前 N 项；扫描中按计数/时间节流回调 `(found, ignored)` 整数，不传递格式化字符串。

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
- 界面使用内置 `clam` 主题 + 自定义 `ttk.Style` 配色，无第三方必需依赖。
- 点击"1. 扫描预览"或"2. 开始生成"后，GUI 禁用相应按钮并在 `threading.Thread(..., daemon=True)` 中执行 `scan_project()` 或 `export_scanned_files()`，避免阻塞 Tkinter 主线程。
- 后台线程不直接操作任何 Tkinter 控件，而是通过 `queue.Queue` 发送 `("progress", msg)`、`("scan_done", ...)`、`("export_done", ...)`、`("cancelled", ...)`、`("error", ...)` 消息；主线程通过 `root.after(100, self._poll_queue)` 定时轮询队列并更新状态栏与只读日志区。
- **配置持久化**：启动时通过 `load_config()` 从用户配置目录读取 JSON 配置回填界面参数；扫描或生成前、窗口关闭时通过 `save_config()` 写入（临时文件替换避免损坏）；配置损坏时在日志区提示并安全回退默认值。
- **菜单栏与首次引导**：顶部「帮助」菜单提供快速上手、支持格式与常见问题、检查更新、项目主页/Releases/Issues 链接和关于弹窗。首次启动时自动弹出引导页（含勾选框与示例输出），用户可通过配置标记控制是否再次自动显示。
- **手动检查更新**：后台线程调用 `check_for_updates()` 查询 GitHub Releases API，结果通过 `root.after()` 回主线程展示；断网或失败不影响本地功能。
- 任务完成后，日志区输出统计摘要、超限文件提示以及所有被跳过文件的原因（`stats.issues`），并启用"打开输出目录"按钮。

### 5. 敏感文件基础防护（`is_sensitive_file`）

- `core.py` 内置 `DEFAULT_SENSITIVE_PATTERNS`（`.env`、`.env.*`、`*.pem`、`*.key`、`*secret*`、`*credentials*`），扫描阶段基于文件名和相对路径做大小写不敏感匹配并标记 `is_sensitive=True`。
- GUI 预览清单中将敏感文件标为 `⚠ 敏感文件` 且默认不勾选；用户手动勾选时弹出二次确认窗口。
- **核心层强制授权**：`export_scanned_files()` 要求显式传入 `allow_sensitive=True` 才允许导出敏感文件，否则抛出 `ValueError`；GUI 层根据用户确认结果自动透传该参数。
- 该机制属于基础文件名规则防护，不扫描文件内容，不宣称可识别所有密钥或敏感信息。

### 6. 任务取消与临时文件替换（`TaskCancelledError`）

- 扫描与生成均接收 `threading.Event` 作为取消信号，在遍历、读取、写入前周期性检查；取消后立即抛出 `TaskCancelledError` 停止后续处理。
- 导出阶段先将各卷写入同目录临时文件（`.scribefold_tmp_*`），全部写完后再逐个调用 `replace()` 替换为目标 `.md` 文件。若在替换前取消或出错，自动清理已登记的临时文件，不删除输出目录中已有的其他文件。
- GUI 支持可选的 `tkinterdnd2` 文件夹拖拽，未安装时自动回退为标准 `tk.Tk()`。

---

## 五、当前架构限制（v0.5）

1. **多卷替换非事务级原子性**：`export_scanned_files()` 通过 `temp_file.replace(final_file)` 逐卷替换；若多卷替换中途失败，已增加明确报错提示已写入的卷名，但不会自动回滚已替换完成的卷。
2. **重复导出旧分卷残留**：多次导出到同一目录且本次分卷数少于上次时，不会自动清理历史多余分卷。
3. **大文件体积检查存在极小竞态窗口**：`read_text_file()` 先 `stat()` 再 `read_bytes()`，极端情况下文件在检查后瞬间变大可能突破上限；后续可在 v1.0 改为有界读取。
4. **表格显示行数上限**：为防止 Tkinter `Treeview` 渲染数万行导致主线程卡顿，单次最多渲染前 `2,000` 条筛选结果，超出时提示用户使用搜索或类型筛选缩小范围。
5. **无 CLI、多语言与 GUI 自动化测试**：CLI、中英文双语与深浅色主题留待后续版本；当前自动化测试覆盖 core.py、config.py 与 updater.py。