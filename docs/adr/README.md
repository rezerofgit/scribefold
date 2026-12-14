# 架构决策记录（ADR）

本目录用于记录 Scribefold（折简）开发过程中已经实际做出的重要技术与架构决策，便于后续维护时追溯"当初为什么这样选"。

## 记录原则

- **只记录真实决策**：仅在项目已经落地的重大技术选型、架构边界或权衡时新增 ADR，不为凑数量编写文档。
- **固定结构**：每份 ADR 统一包含以下部分：
  - **Status**：当前状态（如 `Accepted`、`Superseded`）
  - **Context**：当时的背景与约束
  - **Decision**：最终做出的决策
  - **Consequences**：带来的正面收益与代价/限制
  - **Alternatives**：曾考虑过但未采用的替代方案
- **编号规则**：采用三位递增数字 + 英文短横线标题，例如 `001-xxx.md`。

## ADR 索引

| 编号 | 标题 | 状态 |
|---|---|---|
| [001](001-python-and-tkinter-for-desktop-gui.md) | 使用 Python 标准库与 Tkinter（+ sv-ttk）构建桌面端 | Accepted |
| [002](002-local-first-and-markdown-output.md) | 坚持纯本地处理并以 Markdown 为核心输出格式 | Accepted |
| [003](003-char-based-splitting-and-byte-size-guard.md) | 采用字符数分卷与前置字节上限保护，避免静默截断源码 | Accepted |
| [004](004-two-step-preview-and-temp-file-writes.md) | 采用两步式扫描预览与临时文件替换机制 | Accepted |
| [005](005-scan-safety-boundaries.md) | 建立三层扫描排除规则与候选文件数量安全上限 | Accepted |