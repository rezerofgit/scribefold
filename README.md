# Scribefold · 折简

> Turn scattered files into AI-ready context.
> 把分散的资料，整理成 AI 能读懂的上下文。

Scribefold（折简）是一个本地运行的桌面工具，用于将本地代码项目自动扫描、过滤并整理为结构化的 Markdown 文档，方便一次性提供给 ChatGPT、Claude、Gemini 等网页版 AI 进行分析。

---

## 当前状态（v0.2）

目前项目处于 **v0.2 阶段**，已支持通过 Python 源码启动桌面图形界面使用；Windows 免安装 EXE 打包计划在 v0.4（MVP）阶段提供。

### 已实现功能

- **纯本地处理**：所有文件扫描与文档生成均在本地完成，不联网、不上传文件。
- **图形界面操作**：基于 Tkinter（配合 `sv-ttk` 主题）的单窗口中文界面，后台线程执行，界面不卡顿。
- **自动目录树与结构化输出**：生成包含项目信息、ASCII 目录树及带语言标识代码块的 Markdown 文档。
- **动态代码围栏**：自动检测源码中的连续反引号，避免嵌套代码块破坏 Markdown 格式。
- **按字符数自动分卷**：默认单卷上限 `100,000` 字符，以完整文件为单位分卷；超长源码文件会完整保留在独立卷中，不做静默截断。
- **默认过滤与安全跳过**：自动忽略常见构建/依赖目录（如 `.git`、`node_modules`、`target`、`__pycache__`、`.pytest_cache` 等）及二进制文件，单文件超过 `10 MB` 时安全跳过并在日志中提示原因。

### 已知限制与后续计划

- 暂不支持生成前的文件清单预览与手动勾选（计划 v0.3）。
- 暂未内置 `.env`、`*.key` 等敏感文件的专门告警与排除（计划 v0.3，目前提交 AI 前请自行确认）。
- 暂不支持中途取消任务与拖拽目录（计划 v0.3）。
- 暂不支持 Word / Excel / PDF 等非纯文本办公文档。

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

使用步骤：

1. 选择本地**项目目录**（输出目录会自动填充，也可手动修改）。
2. 按需调整**单卷最大字符数**与**忽略目录**。
3. 点击**开始生成**，完成后可点击**打开输出目录**查看生成的 `.md` 文件。

---

## 文档与开发

如果你希望了解内部架构、运行单元测试或参与开发，请参阅：

- [架构说明（Architecture）](docs/architecture.md)
- [开发指南（Development）](docs/development.md)
- [架构决策记录（ADR）](docs/adr/README.md)

---

## License

本项目采用 [MIT License](LICENSE) 开源。