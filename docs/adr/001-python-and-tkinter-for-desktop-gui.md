# ADR-001：使用 Python 标准库与 Tkinter（+ sv-ttk）构建桌面端

- **Status**：Accepted

## Context

Scribefold 的目标是面向不熟悉命令行或不想配置开发环境的 Windows 用户，提供一个轻量、免安装、开箱即用的本地代码整理桌面工具。项目前期已通过单文件 Python + Tkinter 原型验证了核心处理逻辑。

在进入正式工程化（v0.1 / v0.2）时，需要确定桌面端技术栈以及核心逻辑的组织方式。

## Decision

1. **核心处理逻辑（`scribefold/core.py`）仅使用 Python 3.10+ 标准库**，不引入第三方重型依赖。
2. **桌面界面（`scribefold/gui.py`）继续使用内置 Tkinter**，仅引入轻量的 `sv-ttk` 改善视觉外观，并在未安装 `sv-ttk` 时自动回退到默认 ttk 主题。
3. **强制核心逻辑与 GUI 解耦**：`core.py` 不依赖 `tkinter`，GUI 通过后台线程 + `queue.Queue` + `after()` 调用核心接口。

## Consequences

**优点**：
- 依赖极少（`requirements.txt` 仅 1 个轻量依赖），本地调试与后续 PyInstaller 打包体积更可控。
- 复用已有验证过的 Python 原型，降低开发与维护成本。
- 核心逻辑独立可测（`pytest` 无需启动图形界面），也为未来扩展 CLI 留出接口。

**代价与限制**：
- Tkinter 在复杂表格、拖拽、动画等现代桌面交互上能力有限（例如 Windows 高 DPI 需要显式调用 `SetProcessDpiAwareness(1)` 适配）。
- 视觉上限低于原生 Qt 或前端框架。

## Alternatives

- **PySide6 / PyQt6**：界面能力强，但依赖体积大、打包复杂，且 PyQt6 需处理许可证合规问题，不符合当前轻量化与快速验证目标。
- **Tauri / Electron**：跨平台与 UI 自由度高，但需要引入 Rust/Node.js 构建体系或重写核心 Python 逻辑，开发成本过高。
- **纯 CLI 工具**：无法满足"普通 Windows 用户双击即用"的核心定位。

## Update（v0.5.0）

- 实测发现第三方主题 `sv-ttk` 在 Windows 高 DPI 下拖动窗口缩放时，因贴图元素纯 CPU 重绘导致严重卡顿。
- v0.5.0 移除 `sv-ttk`，改用 Tkinter 内置 `clam` 主题配合自定义 `ttk.Style`；窗口缩放恢复流畅，且 GUI 重新回到零第三方必需依赖。