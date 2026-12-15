[![CI](https://github.com/rezerofgit/scribefold/actions/workflows/ci.yml/badge.svg)](https://github.com/rezerofgit/scribefold/actions/workflows/ci.yml)

# Scribefold · 折简

> Turn scattered files into AI-ready context.
> 把分散的资料，整理成 AI 能读懂的上下文。

Scribefold（折简）是一个本地运行的桌面工具，用于将本地项目或文件夹中的文本资料自动扫描、过滤并整理为结构化的 Markdown 文档，方便一次性提供给 ChatGPT、Claude、Gemini 等网页版 AI 进行分析。

---

## 状态

✅ **v0.5.0 已完成** — 稳定性与首次使用体验升级。

- **v0.1**：核心文件扫描、忽略规则、安全文本读取、目录树、动态代码围栏与字符数分卷
- **v0.2**：桌面 GUI、后台线程防卡顿、Windows 高 DPI 适配与开发文档
- **v0.3**：两步式扫描预览与手动勾选、敏感文件默认排除与二次确认、任务取消与临时文件清理、可选文件夹拖拽
- **v0.4（MVP）**：系统强制排除与特殊文件拦截、50,000 候选文件安全上限与进度耗时、300ms 防抖搜索与类型/状态筛选、核心层敏感文件授权校验、Windows 免安装 EXE
- **v0.5**：内置 `clam` 主题修复窗口缩放卡顿（零第三方必需依赖）、JSON 配置持久化、首次使用引导与帮助/关于入口、手动检查更新、GitHub Actions CI/Release 自动化

后续方向包括中英文双语、深浅色主题、CLI 与 AI 工具集成评估，以及更多输入资料类型和导出格式。具体规划请参阅 [Roadmap](docs/ROADMAP.md)。当前版本支持范围以 README 和最新 Release 说明为准。

---

## 核心特性

- **纯本地处理**：所有扫描与导出均在本地完成，不联网、不上传文件（仅"检查更新"在用户主动点击时查询 GitHub Releases）。
- **开箱即用**：提供 Windows 64 位免安装可执行文件（`.exe`），源码运行也仅依赖 Python 标准库。
- **安全与可控**：
  - 内置不可关闭的系统强制排除（如 `$RECYCLE.BIN`、`System Volume Information` 及 Socket/符号链接等非普通文件）。
  - 选择磁盘根目录或主目录时弹窗提醒；超过 `50,000` 个候选文件自动暂停并支持查看前 N 项。
  - `.env`、`*.pem`、`*.key` 等敏感文件默认排除，手动勾选需二次确认。
- **快速定位与配置记忆**：支持文件名/路径搜索（300ms 防抖）、按状态与类型筛选；自动记住最近使用的目录、分卷参数与忽略规则。
- **结构化 Markdown 输出**：自动附带项目信息、ASCII 目录树、语言标识与动态代码围栏；按字符数自动分卷（默认 `100,000` 字符），超长单文件独立成卷不静默截断，超过 `10 MB` 的异常大文件安全跳过并在日志中提示。

---

## 快速开始（Windows）

### 方式一：直接下载 EXE（推荐）

前往 [Releases](https://github.com/rezerofgit/scribefold/releases) 页面下载最新版 `Scribefold-v0.5.0-win64.exe`，双击即可运行（可对照 Release 页附带的 `.sha256` 校验值验证文件完整性）。

### 方式二：从源码运行（Python 3.10+）

```powershell
git clone https://github.com/rezerofgit/scribefold.git
cd scribefold
# 零第三方必需依赖，直接运行
python -m scribefold
```

> *（可选）* 如需启用文件夹拖拽，可额外安装 `pip install tkinterdnd2`。

**使用步骤**：

1. 选择本地**项目目录**（输出目录会自动填充，也可手动修改）。
2. 点击 **1. 扫描预览**，通过搜索、类型或状态筛选确认需要导出的文件。
3. 按需调整**单卷最大字符数**，点击 **2. 开始生成**，完成后可点击 **打开输出目录** 查看 `.md` 文件。

---

## 文档与开发

如果你希望了解内部架构、运行单元测试、本地打包或参与开发，请参阅：

- [产品路线图（Roadmap）](docs/ROADMAP.md)
- [架构说明（Architecture）](docs/architecture.md)
- [开发指南（Development）](docs/development.md)
- [架构决策记录（ADR）](docs/adr/README.md)

---

## License

本项目采用 [MIT License](LICENSE) 开源。