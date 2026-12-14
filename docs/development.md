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
  - EXE 打包依赖 `pyinstaller`（仅开发者打包时需要）。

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

当前 `tests/test_core.py`（共 16 项用例）覆盖以下核心场景：

- 多层嵌套目录、空目录及默认忽略目录/文件模式过滤
- 中文与空格路径、UTF-8 / UTF-8 BOM 读取、二进制文件跳过及 `\r\n` 换行符归一化
- 不可读文件异常容错（通过 `monkeypatch` 模拟 `PermissionError`，跨平台运行）
- 动态代码块围栏（含连续反引号内容）
- 多卷拆分、单卷与多卷头部文件数格式、超长单文件（>200,000 字符）完整保留不截断
- 超过单文件字节上限时的安全跳过
- 敏感文件默认识别与排除、基于扫描清单的手动勾选导出
- 任务取消时清理临时文件且保留输出目录已有文件
- 系统强制排除目录生效、非普通文件（Socket）安全跳过、达到扫描上限抛出带部分结果的异常
- 核心导出接口未授权拦截敏感文件、临时文件写入中途失败时的清理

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

## 五、打包方式说明（Windows）

项目根目录已提供 `main.py` 作为 PyInstaller 启动入口（解决包内相对导入问题）。打包前需安装 PyInstaller：

```powershell
pip install pyinstaller
```

### 1. 构建目录版（`--onedir`，推荐先用于本地验证）

```powershell
pyinstaller --noconfirm --clean --windowed --onedir --name "Scribefold" --collect-data sv_ttk main.py
```

### 2. 构建单文件版（`--onefile`，用于 Release 分发）

```powershell
pyinstaller --noconfirm --clean --windowed --onefile --name "Scribefold-v0.4.0-win64" --collect-data sv_ttk main.py
```

> 若环境中安装了 `tkinterdnd2` 并希望打包进 EXE，可额外追加 `--collect-all tkinterdnd2`；若有图标文件，追加 `--icon=assets/icon.ico`。

### 3. 生成 SHA256 校验值

```powershell
Get-FileHash .\dist\Scribefold-v0.4.0-win64.exe -Algorithm SHA256 | Format-List
```

### 4. 分发建议

- **目录版**：将 `dist\Scribefold\` 整个文件夹压缩为 `Scribefold-win64.zip` 分发，用户解压后双击 `Scribefold.exe`。
- **单文件版**：直接分发 `Scribefold-v0.4.0-win64.exe`，适合只想要单个文件的用户。
- **杀毒误报**：PyInstaller 打包的 `.exe` 可能被杀毒软件误报（尤其 `--onefile` 模式），属于已知现象。源码开源可审计，Release 页面提供 SHA256 校验值供用户自行验证。