# 视界笔记 (Vision-Note) 个人项目简介模板

以下 4 套文案全部基于仓库 `v1.1.0` 的真实实现与实测数据编写，可直接复制粘贴使用，无虚构功能或指标。

> **核心实测基准口径**（方便微调替换）：
> - 测试视频时长 `18m53s`（1FPS 抽帧基线 `1,133` 帧，按 `258 tokens/frame` 估算约 `292,314` 视觉 Token）
> - 零 Token 视听交叉验证预筛选后保留 `8` 张高清真实原图（约 `2,064` 视觉 Token，省 **`99.29%`**）
> - `selective` 按需精读模式默认仅送 `3` 张高价值原图给模型（约 `774` 视觉 Token，有效视觉 Token 省 **`99.74%`**）；`zero_vision` 纯文本模式下视觉 Token 降为 `0`（原图仍按时间戳截取嵌入笔记）

---

## 一、GitHub Repo 一句话 / About 简介

### 中文版（适合 About Description 或置顶卡片）
> 零界面、AI 智能体原生的低 Token 视频归档 MCP 服务：本地字幕清洗 + 零 Token 视听交叉验证 + 按需精读 1–3 张真实原图（实测视觉 Token 省 99.74%），一键输出连贯图文 Obsidian Markdown 与离线 SVG 逻辑图。

### 英文版（适合 GitHub Repository Description）
> Zero-UI, agent-native low-token video-to-note MCP server (pure Python stdlib): transcript cleaning, zero-token A/V cross-validation, selective real-frame inspection (99.74% visual token saved on 18m53s benchmark), and Obsidian/offline-SVG HTML export.

### 推荐 Repository Topics
`mcp` `mcp-server` `agent-native` `video-to-note` `obsidian` `token-optimization` `ffmpeg` `python` `dsh-plugin` `deepseek-harness` `mermaid`

---

## 二、技术简历 STAR 要点

### 精简版（3 条，可直接放项目经历）
- **背景与目标**：针对长视频归档到知识库时视觉模型 Token 成本高、字幕冗余重及脱离原画易产生幻觉的痛点，独立设计并开源零界面、纯 Python 3 标准库的智能体原生视频归档插件 **Vision-Note (v1.1.0)**。
- **架构与核心优化**：实现「字幕优先 / ASR 兜底 → 本地去水分清洗 → 零 Token 视听交叉验证（FFmpeg 场景变化 + 音频 RMS 能量/静音段，冲突优先信音频）→ FFmpeg 截取真实原图 → 三档视觉模式（`selective` / `zero_vision` / `full`）」流水线；在 `18m53s` 视频（1FPS 基线 `1,133` 帧）实测中，预筛选至 `8` 张原图省 **`99.29%`**，`selective` 仅实际读图 `3` 张，有效视觉 Token 省 **`99.74%`**（约 `292K → 774` tokens）。
- **工程化与生态交付**：基于纯标准库实现 `stdio` + `Streamable HTTP` 双传输 MCP Server（8 个工具 + 3 个 Prompt），支持 `agent-native` 零额外 Key 模式与 OpenAI 兼容 / Gemini / Ollama / LM Studio 多模型路由；配套 SQLite 关键词脉络索引、Obsidian Markdown（YAML + `[[双链]]` + Mermaid）与零 CDN 深浅色自适应 SVG 离线 HTML，适配 Antigravity、Claude Code、Codex、Cursor、Windsurf、Cline、DeepSeek Harness (`dsh`) 及豆包工作模式。

### 单句亮点版（适合简历顶部摘要或作品集卡片）
> 开源零依赖视频归档 MCP 服务 Vision-Note（纯 Python 3 标准库，8 工具双传输），通过音频优先交叉验证与 `selective` 按需读图将 `18m53s` 视频的视觉 Token 从 `1,133` 帧压至 `3` 帧（省 **`99.74%`**），一键生成 Obsidian 笔记与离线 SVG 逻辑图。

---

## 三、自媒体 / 朋友圈 / 社区发布文案

### 短版（适合朋友圈 / 即刻 / X）
> 把一个开源小工具打磨到了 v1.1：**视界笔记（Vision-Note）**。
>
> 没有花哨前端，零第三方运行时依赖（纯 Python 标准库），直接把视频、文件夹或链接扔进 AI 聊天框，自动产出：
> - 一眼抓重点 + `1→N` 时间序连贯图文（嵌真实原图，不瞎编）
> - 仅在真有口诀时才渲染口诀栏
> - Obsidian Markdown（Mermaid）+ 零 CDN 离线 SVG HTML
> - 多个视频自动汇总成跨篇规律总文档
>
> 算了笔真实的 Token 账：`18m53s` 的视频按 1FPS 是 `1,133` 帧，预筛选留 `8` 张原图省 `99.29%`；默认 `selective` 模式只让模型看 `3` 张关键原图，有效视觉 Token 省 **`99.74%`**。纯口播还能开 `zero_vision` 做到 **0 视觉 Token**。
>
> 支持 Antigravity / Claude Code / Cursor / Codex / DeepSeek Harness (`dsh`) / 豆包工作模式。MIT 开源，欢迎来玩。
> GitHub：`https://github.com/sincererg/-Vision-Note-`

### 中长版（适合掘金 / 少数派 / V2EX / 小红书图文首帖）
> **标题参考**：我做了一个「零界面、纯标准库」的视频转笔记 MCP 插件，把 18 分钟视频的视觉 Token 压掉了 99.74%
>
> 看长课程、技术录屏或复盘视频时，我最烦两件事：一是把视频喂给多模态模型太烧 Token，二是工具强行生成一堆华丽但跟原图对不上的“AI 总结”。
>
> 所以我做了 **视界笔记（Vision-Note）v1.1**，核心思路很简单：**把能用确定性算法干的活，全部留在本地用 0 Token 干完**：
> 1. **字幕先洗一遍**：本地去掉滚动字幕重叠行和口语停顿词，再喂给模型。
> 2. **0 Token 视听交叉验证**：用 FFmpeg 扫画面切换和音频能量/静音段，**冲突时优先信音频逻辑锚点**，把 18m53s（1FPS 共 `1,133` 帧）先筛成 `8` 张真实高清原图（省 `99.29%`）。
> 3. **按需读图**：默认 `selective` 模式只把最有价值的 `3` 张原图交给模型看，有效视觉 Token 直接省 **`99.74%`**；纯口播还能切 `zero_vision`（0 视觉 Token，原图照样按时间戳插进笔记）。
> 4. **不装前端，聊天即工作台**：纯 Python 3 标准库实现 `stdio` + `Streamable HTTP` 双传输 MCP Server（8 个工具），一份代码接 Antigravity、Claude Code、Codex、Cursor、Windsurf、Cline、DeepSeek Harness (`dsh`) 和豆包工作模式。
> 5. **交付物拿来即用**：Obsidian 兼容 `note.md`（带 Mermaid 思维逻辑图）+ 单文件零外部 CDN 的离线 `document.html`（内置深浅色自适应 SVG 流程图），看完确认后还能一键只删原视频、永久保留高清原图和笔记。
>
> 项目已按 MIT 协议开源，欢迎提 Issue 或交流：`https://github.com/sincererg/-Vision-Note-`

---

## 四、面试 60 秒口头介绍

### 逐字稿（约 180–210 字，语速正常约 55 秒）
> “我近期独立开源了一个叫 **Vision-Note（视界笔记）** 的项目，它是一个**零界面、纯 Python 3 标准库**实现的视频归档 MCP 服务，主要解决长视频转结构化笔记时 Token 成本高、幻觉多、部署重的问题。
>
> 我把整个流水线拆成了本地确定性处理和按需多模态理解两部分：先走字幕优先与本地去水分清洗，再用 FFmpeg 做零 Token 的视觉切换与音频能量交叉验证——两者冲突时优先信任音频逻辑锚点，避免只看花哨转场误判重点。在一条 `18 分 53 秒` 视频的实测中，1FPS 基线有 `1,133` 帧，预筛选降到 `8` 张原图省了 `99.29%`；默认 `selective` 模式只让模型实际读 `3` 张关键帧，有效视觉 Token 压缩了 **`99.74%`**，纯口播场景甚至支持 `0` 视觉 Token。
>
> 工程上我坚持零第三方运行时依赖，用标准库实现了 `stdio` 和 `Streamable HTTP` 双传输的 8 个 MCP 工具，能直接接入 Claude Code、Cursor、DeepSeek Harness、豆包工作模式等多个宿主，同时输出带 Mermaid 的 Obsidian Markdown 和零外部 CDN 的离线 SVG HTML，并内置 SQLite 检索和阅后安全清理。”

### 常见追问速答提示
- **为什么冲突时优先信音频而不是画面？** 讲解类/录屏视频中，鼠标晃动、弹窗切换、滚屏会产生高视觉场景分，但真正决定概念转折与结论的是讲者的语义与声学能量变化，因此以音频作为逻辑锚点、画面原图作为事实校验更稳。
- **为什么坚持零第三方运行时依赖？** MCP 插件需要在用户本机和各类宿主（Antigravity / Codex / DSH 等）中低摩擦运行，纯标准库避免了 `pip` 环境冲突、二进制依赖安装失败和版本漂移，仅复用系统级 FFmpeg（以及可选的 `yt-dlp`）。
- **`99.74%` 是怎么算出来的？** 以 1FPS 全帧采样作基线（`18m53s = 1,133` 帧，`258 tokens/frame` 估算约 `292,314` tokens）：预筛到 `8` 帧是 `(1133 - 8) / 1133 = 99.29%`；`selective` 仅送 `3` 帧是 `(1133 - 3) / 1133 = 99.74%`。
