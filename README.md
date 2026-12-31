# 视界笔记 (Vision-Note) v1.1

> **零界面、AI 智能体原生的低 Token 视频归档插件。**
> 把 1 个视频、一个文件夹或公开链接直接扔进聊天栏，自动生成**一眼抓重点、时间序 `1→N` 连贯、带真实原图与思维逻辑图**的 Obsidian Markdown 与单文件离线 HTML。

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![MCP Compatible](https://img.shields.io/badge/MCP-stdio%20%7C%20HTTP-2563EB)](https://modelcontextprotocol.io/)
[![Zero Dependencies](https://img.shields.io/badge/Runtime-Pure%20Stdlib-16A34A)](#快速安装)
[![License: MIT](https://img.shields.io/badge/License-MIT-F59E0B.svg)](LICENSE)

## 为什么做视界笔记？（和常见工具有什么不同）

| 维度 | 常见桌面视频笔记（如 BiliNote） | 云端笔记工具（如 NotebookLM） | 视界笔记（Vision-Note） |
| :--- | :--- | :--- | :--- |
| 运行形态 | Web / 桌面客户端界面 | 云端网页端 | **零界面、AI 智能体原生**（聊天即工作台） |
| 本地与隐私 | 需部署前后端或装客户端 | 上传至云端托管 | **本地优先 Vault**（Obsidian MD + 离线 HTML） |
| Token 控制 | 字幕优先 + 占位符补图 | 黑盒云端计费 | **本地字幕去水分清洗 + 零 Token 预筛选 + 按需仅看 1–3 张图 / 纯文本 0 视觉 Token** |
| 视听冲突处理 | 单通道为主 | 文本摘要为主 | **音频逻辑锚点优先** + 真实高清原图核对 |
| 阅后空间管理 | 需手动清理 | 无本地视频概念 | **确认后一键仅删大视频，永久保留原图与笔记** |

## v1.1 核心升级

```mermaid
flowchart LR
    A["视频 / 文件夹 / URL"] --> B["字幕优先 / ASR 兜底\n+ 本地去水分清洗"]
    B --> C["零 Token 视听交叉验证\n冲突优先信音频"]
    C --> D["FFmpeg 截高清原图\n按需仅读 1–3 张 / 0 视觉 Token"]
    D --> E["Obsidian note.md\n(一眼抓重点 + Mermaid)"]
    D --> F["离线 document.html\n(重点速览 + 内联 SVG 流程图)"]
```

- **超低 Token 双通道流水线**：
  - `asr.clean_transcript_segments()`：本地去重滚动字幕重叠行、剔除口语停顿词、合并相邻短句，不消耗 LLM Token。
  - 3 种读图模式：`selective`（默认，仅送 1–3 张高价值代表帧给模型）、`zero_vision`（0 视觉 Token，原图仍按时间戳插进笔记）、`full`（全帧精读）。
  - `yt-dlp` 默认携带 `--no-playlist`，避免单个播放列表链接误下载整套视频。
- **高可读性 v1.1 笔记标准**：
  1. **一眼抓重点**：顶部一句话主旨 + 清晰核心要点。
  2. **连贯 `1→N` 图文精读**：严格按时间序推进（不再打乱切成零散板块）；每节**先总结截图内容 + 嵌入真实原图 → 直接列出关键点 → 衔接说明**。
  3. **条件口诀**：仅当视频确实有口诀时才渲染「口诀」栏，没有就彻底省略。
  4. **全片行文脉络 + 思维逻辑图**：`note.md` 内嵌标准 Mermaid `flowchart TD`；`document.html` 内置**零外部 CDN 的深浅色自适应 SVG 流程图**、可复制 Mermaid 源码，以及侧边栏**「仅看重点 / 完整展开」**与**「隐藏/显示标注」**开关。
- **多视频跨篇总文档**：批量归档 `≥ 2` 篇时自动产出对比总表、共性关键词、`[[wikilinks]]` 双向链接与跨视频结构总览图（`synthesis.md` + `synthesis.html`）。
- **纯 Python 3 标准库 + 标准 MCP**：零第三方运行时依赖，支持 `stdio` 与 `http` 双传输，适配 **Antigravity、Claude Code、Claude Desktop、Codex、Cursor、Windsurf、Cline** 等。

## 快速安装

前提：Python 3.10+、系统已安装 `FFmpeg`（可选：`yt-dlp` 用于下载公开视频链接）。

```bash
# 安装到 Antigravity
python install.py --target antigravity

# 安装到 OpenAI Codex
python install.py --target codex

# 打印 Claude Code / Cursor / Windsurf / Cline / ChatGPT Connectors 配置
python install.py --print-config
```

## 无界面 CLI 速查

```bash
# 检查环境、视觉模式与归档库统计
python -m vision_note status

# 一键批量归档（默认按需仅看 1–3 张高价值原图）
python -m vision_note archive "D:\videos" "https://www.youtube.com/watch?v=..."

# 纯文本零视觉 Token 模式（常规口播推荐，仍自动按时间戳插入真实原图）
python -m vision_note archive "D:\videos\talk.mp4" --vision-mode zero_vision

# 用 v1.1 最新模板重渲已归档笔记
python -m vision_note rerender <note_id>

# 关键词优先检索
python -m vision_note search "嵌套if" --stage practice

# 阅后一键安全删除原视频（仅删大视频，永久保留原图与笔记）
python -m vision_note cleanup <note_id>
```

## 环境变量（可选，见 [.env.example](.env.example)）

默认 `agent-native` 模式无需任何额外 API Key，由宿主 AI 智能体直接精读筛选出的少量原图；也支持接入：
- **OpenAI 兼容接口**（OpenAI / DeepSeek / OpenRouter / Qwen-VL / SiliconFlow）
- **Google Gemini 原生接口**
- **本地模型**：Ollama / LM Studio
- **视觉模式**：`VISION_NOTE_VISION_MODE=selective | zero_vision | full`、`VISION_NOTE_MAX_VISION_FRAMES=3`

## 归档目录结构（默认 `~/.vision-note/vault`）

```text
vault/
├── index.db                               # SQLite 关键词与三段知识脉络索引
├── sources/                               # 下载托管的原视频（阅后可一键删除）
├── notes/<YYYY-MM-DD>_<标题>_<id>/
│   ├── note.md                            # Obsidian Markdown（YAML + [[双链]] + Mermaid）
│   ├── document.html                      # 单文件离线 HTML（重点速览 + SVG 流程图）
│   ├── meta.json                          # 完整结构化元数据
│   └── images/frame_XX_MM-SS.jpg          # 高清真实原画面截图
└── batches/<YYYY-MM-DD>_batch_<id>/
    ├── synthesis.md                       # 跨视频规律总文档（含 Mermaid 总览图）
    ├── synthesis.html                     # 离线 HTML 总文档（含 SVG 总览图）
    └── manifest.json
```

## 运行单元测试

```bash
python -m unittest discover -s tests -v
```

## MCP 工具列表（8 个）

- `vision_note_batch_archive` / `vision_note_inspect_frames` / `vision_note_commit_annotations`
- `vision_note_search` / `vision_note_synthesize` / `vision_note_cleanup_source`
- `vision_note_reanalyze` / `vision_note_status`

## 合规与许可

- 本工具仅面向公开合法或个人拥有使用权的音视频资料学习归档；遇登录/反机器人验证会立即停止并提示用户本地处理，不提供任何绕过机制。
- 基于 [MIT License](LICENSE) 开源。
