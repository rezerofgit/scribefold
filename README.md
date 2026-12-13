# Scribefold · 折简

> Turn scattered files into AI-ready context.
> 把分散的资料，整理成 AI 能读懂的上下文。

Scribefold（折简）是一个本地运行的桌面工具，用于将本地代码项目自动扫描、过滤并整理为结构化的 Markdown 文档，方便一次性提供给 ChatGPT、Claude、Gemini 等网页版 AI 进行分析。

---

## 状态

✅ **v0.3 已完成** — 文件清单预览、敏感文件基础防护与任务取消（源码运行版）。

- **v0.1**：核心文件扫描、忽略规则、安全文本读取、目录树、动态代码围栏与字符数分卷
- **v0.2**：基于 Tkinter（`sv-ttk`）的桌面 GUI、后台线程防卡顿、Windows 高 DPI 适配与开发文档
- **v0.3**：两步式扫描预览与手动勾选、敏感文件默认排除与二次确认、任务取消与临时文件清理、可选文件夹拖拽

**下一阶段**：**v0.4（MVP）** — 修复 v0.3 边界问题、Windows 免安装 EXE 打包与首次公开发布。

---

## 核心特性

- **纯本地处理**：所有扫描与导出均在本地完成，不联网、不上传文件。
- **生成前可控**：先扫描预览文件清单并手动勾选/排除，`.env`、`*.pem`、`*.key` 等敏感文件默认排除，手动纳入需二次确认。
- **结构化 Markdown 输出**：自动附带项目信息、ASCII 目录树、语言标识与动态代码围栏（避免源码中的反引号破坏格式）。
- **大文件完整保留**：按字符数自动分卷（默认 `100,000` 字符），超长源码文件独立成卷不静默截断；超过 `10 MB` 的异常大文件安全跳过并在日志中提示。
- **可中途取消**：后台线程执行不卡界面，取消后自动清理未完成的临时文件。

---

## 快速开始（Windows）

需要 **Python 3.10+** 环境：

```powershell
# 1. 克隆仓库并进入目录
git clone https://github.com/rezerofgit/scribefold.git
cd scribefold

# 2. 安装轻量界面主题依赖（可选，未安装也可正常运行）
pip install -r requirements.txt

# 3. 启动桌面程序
python -m scribefold
```

（可选）如需启用文件夹拖拽，可额外安装 `pip install tkinterdnd2`。

**使用步骤**：

1. 选择本地**项目目录**（输出目录会自动填充，也可手动修改）。
2. 点击 **1. 扫描预览**，在清单中确认或勾选需要纳入的文件。
3. 按需调整**单卷最大字符数**，点击 **2. 开始生成**，完成后可点击 **打开输出目录** 查看 `.md` 文件。

---

## 文档与开发

如果你希望了解内部架构、运行单元测试或参与开发，请参阅：

- [架构说明（Architecture）](docs/architecture.md)
- [开发指南（Development）](docs/development.md)
- [架构决策记录（ADR）](docs/adr/README.md)

---

## License

本项目采用 [MIT License](LICENSE) 开源。