# Scribefold 开发指南

本文档面向参与开发或本地运行源码的开发者，说明 Windows 环境下的配置、运行、测试与开发规范。面向最终用户的产品介绍与使用说明请参阅根目录 `README.md`。

---

## 一、环境要求

- **操作系统**：Windows（当前首发与主要验证平台）
- **Python 版本**：Python 3.10 及以上（源码使用了 `from __future__ import annotations`、`str | Path` 联合类型语法及 `dataclasses`）
- **核心依赖**：
  - 核心处理模块 `scribefold/core.py` 仅使用 Python 标准库。
  - GUI 主题依赖 `sv-ttk>=2.6.0`（见 `requirements.txt`；若未安装，GUI 会自动回退到 Tkinter 默认主题）。
  - 文件夹拖拽为可选增强，若安装 `tkinterdnd2` 则自动启用，未安装不影响核心功能。
  - 单元测试依赖 `pytest`。

---

## 二、Windows 本地环境搭建

在项目根目录（`scribefold/`）下打开 PowerShell 或 VS Code 内置终端，按顺序执行：

### 1. 创建并激活虚拟环境

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

> 若 PowerShell 提示执行策略限制无法运行脚本，可先在当前用户下放行本地脚本：
>
> ```powershell
> Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
> ```

### 2. 安装运行依赖与测试工具

```powershell
pip install -r requirements.txt
pip install pytest
```

> 如需启用文件夹拖拽功能，额外安装：`pip install tkinterdnd2`

---

## 三、启动与测试命令

### 启动桌面 GUI

```powershell
python -m scribefold
```

### 运行单元测试

```powershell
python -m pytest -v
```

当前 `tests/test_core.py`（共 11 项用例）覆盖以下核心场景：

- 多层嵌套目录、空目录及默认忽略目录/文件模式过滤
- 中文与空格路径、UTF-8 / UTF-8 BOM 读取、二进制文件跳过及 `\r\n` 换行符归一化
- 不可读文件异常容错（通过 `monkeypatch` 模拟 `PermissionError`，跨平台运行）
- 动态代码块围栏（含连续反引号内容）
- 多卷拆分、单卷与多卷头部文件数格式、超长单文件（>200,000 字符）完整保留不截断
- 超过单文件字节上限时的安全跳过
- 敏感文件默认识别与排除、基于扫描清单的手动勾选导出
- 任务取消时清理临时文件且保留输出目录已有文件

---

## 四、开发注意事项

1. **保持核心逻辑与 GUI 解耦**
   - 所有文件扫描、过滤、读取、分卷与 Markdown 生成逻辑必须放在 `scribefold/core.py` 中，禁止在 `core.py` 中引入 `tkinter`。
   - `gui.py` 仅负责界面展示、参数校验与调用 `core.py`。

2. **遵守 Tkinter 线程安全规则**
   - 耗时 I/O 操作必须在后台线程执行，禁止在后台线程中直接修改 Tkinter 控件或 `StringVar`。
   - 线程间通信统一通过 `queue.Queue` + 主线程 `root.after()` 轮询完成。

3. **保持单文件完整性**
   - 正常导出流程中不要向 `export_scanned_files()` 传入会静默截断源码的 `max_file_chars` 限制；内存保护由 `max_file_bytes` 前置拦截承担。

4. **本地隐私边界**
   - 禁止引入自动联网、文件上传或外部 AI API 调用。
   - 日志中仅记录文件路径、状态和跳过原因，不得输出文件内容。

5. **行尾换行符**
   - `read_text_file()` 会将读取到的内容统一转换为 LF（`\n`）。在 Windows 下使用 Git 时，若仅因行尾格式（CRLF/LF）出现工作区差异，请先核对实际内容，不要盲目提交全文件格式变更。

---

## 五、打包方式说明

- **当前状态（v0.3）**：项目目前通过 Python 源码直接运行（`python -m scribefold`），仓库中**尚未包含** PyInstaller 打包脚本、`.spec` 配置文件或可执行程序图标。
- **计划方案（v0.4 MVP）**：计划使用 PyInstaller 构建 Windows 免安装可执行文件（先验证 `--onedir` 目录模式，再评估 `--onefile` 单文件模式与杀毒软件兼容性，并在无 Python 环境的 Windows 机器上完成验证）。在相关配置落地前，不提供预构建 EXE 打包命令。