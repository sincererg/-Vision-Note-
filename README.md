<div align="center">

<img src="assets/logo.svg" width="84" alt="Vision-Note Logo" />

# 视界笔记 (Vision-Note)

**零界面、AI 智能体原生的低 Token 视频归档引擎（MCP + Skill）**

把 1 个视频、整个文件夹或公开视频链接扔进聊天栏，自动完成字幕清洗、零 Token 视听交叉验证与按需读图，<br />
一键交付**一眼抓重点、时间序 `1→N` 连贯、带真实高清原图与思维逻辑图**的 Obsidian Markdown 与离线 HTML。

<p>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python 3.10+" /></a>
  <a href="https://modelcontextprotocol.io/"><img src="https://img.shields.io/badge/MCP-stdio%20%7C%20Streamable%20HTTP-2563EB" alt="MCP Compatible" /></a>
  <a href="#快速开始"><img src="https://img.shields.io/badge/Runtime-Pure%20Stdlib-16A34A" alt="Pure Python Stdlib" /></a>
  <img src="https://img.shields.io/badge/Version-1.1.0-0EA5E9" alt="Version 1.1.0" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-F59E0B.svg" alt="License: MIT" /></a>
</p>

<p>
  <a href="#核心亮点">核心亮点</a> •
  <a href="#实测-token-压缩数据">Token 实测</a> •
  <a href="#架构与工作流">架构图</a> •
  <a href="#小白-30-秒安装零代码直接能用">30 秒安装</a> •
  <a href="#装好后怎么用像聊天一样发视频就行">怎么用</a> •
  <a href="#cli-速查">CLI 速查</a> •
  <a href="#环境变量说明">环境变量</a>
</p>

</div>

---

## 核心亮点

- **零界面、纯标准库**：不装 Electron、不起前端网页、零第三方 Python 运行时依赖；聊天界面即工作台，默认 `agent-native` 模式无需额外 API Key。
- **超低 Token 双通道流水线**：本地先做字幕去重与口语去水分清洗，再做零 Token 视听交叉验证（冲突优先信音频逻辑锚点），提供 `selective`（默认仅读 1–3 帧）、`zero_vision`（0 视觉 Token）与 `full` 三档模式。
- **真实原图，单帧多点小框标注**：由 FFmpeg 按锚点时间戳直接截取高清 `.jpg` 原画面嵌入文档；精读帧在同一张画面上精准标出 **2–4 个不遮挡正文的小框（① ② ③…）**，旁侧同步显示对应要点说明与本帧小结（支持悬停/点击双向高亮），绝不用整屏大框盖住原图。
- **v1.1 高可读性输出标准**：
  1. **一眼抓重点**：顶部一句话主旨 + 精炼核心要点；
  2. **连贯 `1→N` 图文精读**：严格按时间序推进（先总结截图内容并嵌图 → 直接列出关键点 → 上下衔接说明）；
  3. **条件口诀**：仅当视频确实出现口诀时才渲染口诀栏，没有就彻底省略；
  4. **思维逻辑图**：`note.md` 内嵌标准 Mermaid `flowchart TD`，`document.html` 内置**零外部 CDN 的深浅色自适应 SVG 流程图**，并附「仅看重点 / 完整展开」与标注显隐开关。
- **多视频跨篇总文档**：批量归档 `≥ 2` 篇（单条失败自动隔离，不中断整批）时自动产出对比总表、共性关键词、`[[wikilinks]]` 双向链接与跨视频结构总览图（`synthesis.md` + `synthesis.html`）。
- **阅后安全清理空间**：文档满意并确认后，一键仅删除托管的大体积原视频文件，永久保留高清原图、Markdown 与离线 HTML。
- **标准 MCP 双传输全平台互通**：同时支持 `stdio` 与 `Streamable HTTP`，暴露 **8 个 MCP 工具 + 3 个 Prompt 模板**，一份代码适配 Antigravity、Claude Code、Claude Desktop、Cursor、Windsurf、Cline、Codex、**DeepSeek Harness (`dsh`)**、**豆包工作模式**、**WorkBuddy** 与 ChatGPT Connectors。

---

## 实测 Token 压缩数据

以一条 **`18m53s`（1,133 秒）** 的真实教学视频为基准，按 `1 FPS` 抽帧基线与 `258 tokens/frame`（项目内 `ESTIMATED_TOKENS_PER_FRAME` 口径）估算：

| 阶段 / 模式 | 候选/送模帧数 | 估算视觉 Token | 较 1FPS 基线节省 | 原图是否嵌入文档 | 适用场景 |
| :--- | :---: | :---: | :---: | :---: | :--- |
| 1FPS 全帧基线 | `1,133` 帧 | `~292,314` | — | — | 对照基准 |
| 零 Token 视听预筛选 | `8` 张 | `~2,064` | **`99.29%`** | 是（全部 8 张原图） | `full` 全帧精读模式 |
| **`selective` 按需精读（默认）** | **`3` 张** | **`~774`** | **`99.74%`** | 是（全部 8 张原图） | 板书 / 代码 / 图表课程推荐 |
| `zero_vision` 纯文本模式 | `0` 张 | `0` | **`100.00%`** | 是（全部 8 张原图） | 常规口播 / 播客 / 讲座 |

> 注：以上为 `18m53s` 样本实测帧数与固定单帧估算值（实际计费随不同多模态模型分词策略略有差异）；此外，本地 `asr.clean_transcript_segments()` 还会先行合并滚动重复字幕与口语停顿词，进一步压缩文本 Token。

---

## 架构与工作流

```mermaid
flowchart LR
    A["本地视频 / 文件夹\n公开 URL (yt-dlp --no-playlist)"] --> B["字幕优先 / ASR 兜底\n+ 本地去水分清洗"]
    B --> C["零 Token 视听交叉验证\nFFmpeg 场景分 + 音频能量/静音\n冲突优先信音频锚点"]
    C --> D["FFmpeg 截取高清原图\n selective: 仅读 1–3 张\n zero_vision: 0 视觉 Token"]
    D --> E["AI 精读 / 多模型路由\nagent-native | OpenAI | Gemini\nOllama | LM Studio"]
    E --> F["Obsidian note.md\n(YAML + 双链 + Mermaid)"]
    E --> G["离线 document.html\n(零 CDN 自适应 SVG)"]
    E --> H["SQLite index.db\n(关键词 + 三段脉络)"]
    F --> I["≥2 篇自动合成\nsynthesis.md / .html"]
```

---

## 与常见工具对比

| 维度 | 桌面 / Web 端笔记工具（如 BiliNote） | 云端 AI 笔记（如 NotebookLM） | 视界笔记（Vision-Note） |
| :--- | :--- | :--- | :--- |
| **运行形态** | Web / 桌面客户端界面 | 云端网页端 | **零界面、AI 智能体原生**（聊天即工作台） |
| **依赖与部署** | 需部署前后端或安装客户端 | 无需本地部署 | **纯 Python 3 标准库** + 系统 `FFmpeg` |
| **数据与隐私** | 本地或自托管服务器 | 素材上传至云端托管 | **本地优先 Vault**（Obsidian MD + 离线 HTML） |
| **Token 控制** | 字幕优先 + 占位符补图 | 黑盒云端计费 | **本地清洗 + 零 Token 预筛（省 99.29%）+ 按需 3 帧（省 99.74%）/ 0 视觉模式** |
| **视听冲突处理** | 单通道为主 | 文本摘要为主 | **音频逻辑锚点优先** + 高清真实原图核对 |
| **跨平台复用** | 独立界面生态 | 绑定单一网页产品 | **标准 MCP（8 工具）+ Skill**，通吃主流 AI 智能体 |
| **阅后磁盘管理** | 需手动清理 | 无本地大视频概念 | **用户确认后一键仅删原视频，永久保留原图与文档** |

> 不同工具定位互补：如果你偏好完整的可视化 Web 工作台，可以选择 BiliNote；如果你希望直接在现有 AI 编程/办公智能体里「扔视频即得低 Token 归档文档」，Vision-Note 会更轻、更省。

---

## 小白 30 秒安装（零代码，直接能用）

你**不需要懂 GitHub、不需要找命令行、也不需要看懂任何 JSON/YAML 代码**。只要把插件文件夹告诉你的 AI 软件它就会自己装好。

### 方法一（最推荐）：发一句话给你的 AI，自动装好

打开你平时用的 **AI 桌面软件的聊天输入框**（支持 **Antigravity、WorkBuddy、Claude Code、Cursor、Windsurf、Cline、Codex、DeepSeek Harness**），像平时聊天一样，**直接复制下面这句话发给它**：

```text
帮我下载并安装这个 GitHub 插件，并完成我当前软件的配置：https://github.com/sincererg/-Vision-Note-
```

接下来 AI 会自动替你做完 3 件事：
1. 把本仓库代码下载到你的电脑里；
2. 检查并提示是否缺少 `Python` 或 `FFmpeg`；
3. 自动把插件挂载到你正在使用的 AI 软件里。

> 中途如果软件弹窗问你「是否允许执行命令 / 访问文件」，看一眼确认后点 **允许** 就行。

### 方法二：豆包工作模式（拖入压缩包）

1. 点本页面右上角绿色 **`Code`** 按钮 → **`Download ZIP`** 下载并解压。
2. 如果你电脑里已装好 Python，双击或让 AI 帮你跑一下 `python install.py --build-doubao-zip`，会生成 `dist/vision-note-doubao-skill.zip`。
3. 打开豆包电脑端 → 左侧 **「插件·技能·伙伴 → 我的技能 → 新建 → 上传技能」**，把 `.zip` 文件拖进去即可。

> **为什么在豆包 / WorkBuddy 的官方商店里搜不到名字？**
> 官方内置商店需要走腾讯 / 字节开放平台人工审核上架。不需要等审核，用上面的「发链接让 AI 自动装」或「上传压缩包」就能立刻用上。

<details>
<summary><b>🔧 开发者手动安装与各平台详细配置（点击展开）</b></summary>

#### 前置条件

- **Python 3.10+**（零第三方运行时依赖）
- **FFmpeg**（必需，用于音视频探测、场景分析与截图）
- **yt-dlp**（可选，仅在直接输入公开视频链接时需要：`python -m pip install -U yt-dlp`）

#### 克隆仓库与打印全部配置

```bash
git clone https://github.com/sincererg/-Vision-Note-.git
cd -Vision-Note-

# 查看全平台（Claude Code / Cursor / Windsurf / Cline / Codex / dsh / 豆包 / WorkBuddy / ChatGPT）接入参数
python install.py --print-config
```

#### 1. Antigravity

```bash
python install.py --target antigravity
```
自动复制插件与 Skill 到 `~/.gemini/config/plugins/vision-note`。

#### 2. Claude Code

```bash
claude mcp add vision-note -- "python" "/ABSOLUTE/PATH/TO/vision-note/vision_note/mcp_server.py"
```

#### 3. Claude Desktop / Cursor / Windsurf / Cline

将以下配置合并进对应客户端的 MCP 配置文件：

```json
{
  "mcpServers": {
    "vision-note": {
      "command": "python",
      "args": ["/ABSOLUTE/PATH/TO/vision-note/vision_note/mcp_server.py"]
    }
  }
}
```

#### 4. OpenAI Codex

```bash
python install.py --target codex
```
自动安装 Skill 到 `~/.codex/skills/vision-note`，并在 `~/.codex/config.toml` 添加：

```toml
[mcp_servers.vision-note]
command = "python"
args = ["/ABSOLUTE/PATH/TO/vision-note/vision_note/mcp_server.py"]
```

#### 5. DeepSeek Harness (`dsh`)

一键生成带本机真实路径的 `cordis.patch.yml` 片段（基于 `@deepseek-ai/dsh-mcp-client`）：

```bash
python install.py --target dsh
```

支持 `stdio` 与 `streamable-http` 两种挂载方式，完整说明、工具命名规范（`mcp__vision-note__vision_note_*`）及 **向 `awesome-dsh-plugin` / `dshplugin.app` 提交社区插件市场 PR 的步骤** 见：
👉 [integrations/deepseek-harness/README.md](integrations/deepseek-harness/README.md) ｜ [cordis.patch.yml 模板](integrations/deepseek-harness/cordis.patch.yml)

#### 6. 豆包工作模式（Doubao Work）

1. 一键打包合规 `.zip` 技能包（`SKILL.md` 位于压缩包根目录）：
   ```bash
   python install.py --build-doubao-zip
   ```
   产物输出至 `dist/vision-note-doubao-skill.zip`。
2. 在豆包电脑端 **「插件·技能·伙伴 → 我的技能 → 新建 → 上传技能」** 导入该 `.zip`。
3. 启动 Streamable HTTP MCP 服务并在 **「新建自定义连接器」** 中填写 `/mcp` 端点：
   ```bash
   python vision_note/mcp_server.py --transport http --host 127.0.0.1 --port 8766
   ```

完整步骤、网关安全提示及公开商店上架说明见：
👉 [integrations/doubao-work/README.md](integrations/doubao-work/README.md)

#### 7. 腾讯 WorkBuddy

```bash
python install.py --target workbuddy
```
自动安装 Skill 到 `~/.workbuddy/skills/vision-note` 并打印 `mcp.json` 配置片段，合并到 `%USERPROFILE%\.workbuddy\mcp.json`（或 `~/.workbuddy/mcp.json`）后在客户端启用并信任即可。完整步骤见：
👉 [integrations/workbuddy/README.md](integrations/workbuddy/README.md) ｜ [mcp.json 模板](integrations/workbuddy/mcp.json)

#### 8. ChatGPT Connectors / 远程 Streamable HTTP MCP

```bash
python vision_note/mcp_server.py --transport http --host 127.0.0.1 --port 8766
```
健康检查：`GET http://127.0.0.1:8766/health` ｜ MCP 端点：`POST http://127.0.0.1:8766/mcp`。
若需对云端客户端开放，请务必通过带 TLS 与鉴权的反向代理 / 隧道暴露。

</details>

---

## 装好后怎么用？（像聊天一样发视频就行）

装完不需要打开任何新软件，直接在你平时和 AI 聊天的输入框里说人话：

1. **整理新视频**：把 1 个或多个视频文件 / 文件夹直接**拖进聊天框**（或者贴一个公开视频链接），说：
   > `帮我用视界笔记整理这个视频`
   （AI 会自动生成 `note.md` 和双击就能看的 `document.html`，里面含「一眼抓重点」、多点小框标注 + 旁侧要点小结、以及思维逻辑图。）
2. **回查旧笔记**：想复习某个知识点时直接问：
   > `在我的视界笔记里搜一下「MA60」相关的笔记`
3. **清理占空间的大视频**：看完笔记满意后说：
   > `这份笔记满意，帮我删掉原视频（保留截图和文档）`

---

## CLI 速查

不接智能体时，也可直接通过命令行无界面运行：

```bash
# 检查环境（FFmpeg / yt-dlp / ASR / 模型路由 / 视觉模式 / Vault 统计）
python -m vision_note status

# 一键批量归档混合输入（默认 selective 模式，仅推荐看 1–3 张高价值原图）
python -m vision_note archive "D:\videos" "https://www.youtube.com/watch?v=..."

# 纯文本零视觉 Token 模式（常规口播推荐，仍自动按时间戳插入真实原图）
python -m vision_note archive "D:\videos\talk.mp4" --vision-mode zero_vision

# 指定领域模板与关注关键词
python -m vision_note archive "D:\videos\lecture.mp4" --pattern lecture --keywords "PID,稳定性"

# 用最新 v1.1 模板重渲已归档笔记
python -m vision_note rerender <note_id>

# 关键词优先 + 三段脉络检索（concept / practice / summary）
python -m vision_note search "嵌套if" --stage practice

# 合并多篇笔记生成跨视频规律总文档
python -m vision_note synthesize --ids <id1> <id2> --title "C语言条件判断汇总"

# 阅后一键安全删除托管原视频（仅删大视频，永久保留原图与笔记）
python -m vision_note cleanup <note_id>
```

---

## MCP 工具与 Prompt 速查

### 工具（8 个）

| 工具名 | 功能 |
| :--- | :--- |
| `vision_note_batch_archive` | 一键批量归档 1–N 个视频/文件夹/URL，≥2 篇自动生成跨篇总文档 |
| `vision_note_inspect_frames` | 零 Key 智能体模式：返回清洗转写、Pattern 提示与少量推荐精读原图路径 |
| `vision_note_commit_annotations` | 回填标注、要点、连贯脉络、条件口诀与逻辑图，自动重渲 MD/HTML 并重建索引 |
| `vision_note_search` | 关键词优先 + 三段知识脉络（`concept` / `practice` / `summary`）检索 |
| `vision_note_synthesize` | 按 `noteIds` 或关键词合并生成跨视频规律总文档 |
| `vision_note_cleanup_source` | 安全删除原视频释放空间（外部视频需显式 `confirmExternal=true`） |
| `vision_note_reanalyze` | 更换 Pattern、补充字幕或关键词后重新解析（需原视频仍存在） |
| `vision_note_status` | 查看 FFmpeg、yt-dlp、Node、ASR、模型路由、视觉模式与 Vault 统计 |

### Prompt 模板（3 个）

- `archive_videos`：一键批量归档与按需精读工作流
- `refine_micro_details`：对指定笔记查看少量原图并补充精修标注
- `search_and_synthesize`：按关键词检索并合并生成跨视频总文档

---

## Vault 目录结构

默认存储于 `~/.vision-note/vault`（可通过 `VISION_NOTE_VAULT_DIR` 自定义）：

```text
vault/
├── index.db                               # SQLite（notes + keyword_index 索引）
├── sources/                               # 下载托管的原视频（阅后可一键删除）
├── notes/<YYYY-MM-DD>_<标题>_<id>/
│   ├── note.md                            # Obsidian Markdown（YAML + [[双链]] + Mermaid）
│   ├── document.html                      # 单文件离线 HTML（重点速览 + 零 CDN SVG 流程图）
│   ├── meta.json                          # 完整结构化元数据
│   └── images/frame_XX_MM-SS.jpg          # FFmpeg 截取的高清真实原画面
└── batches/<YYYY-MM-DD>_batch_<id>/
    ├── synthesis.md                       # 跨视频规律总文档（含 Mermaid 总览图）
    ├── synthesis.html                     # 离线 HTML 总文档（含 SVG 总览图）
    └── manifest.json
```

---

## 环境变量说明

所有环境变量均为可选，完整模板见 [.env.example](.env.example)。默认 `agent-native` 模式无需配置任何 API Key。

| 变量名 | 默认值 | 说明 |
| :--- | :--- | :--- |
| `VISION_NOTE_PROVIDER` | `auto` | 模型路由：`auto` / `agent-native` / `openai` / `gemini` / `ollama` / `lmstudio` |
| `VISION_NOTE_VISION_MODE` | `selective` | 视觉读图策略：`selective` / `zero_vision` / `full` |
| `VISION_NOTE_MAX_VISION_FRAMES` | `3` | `selective` 模式下最多推荐送模精读的原图数量 |
| `VISION_NOTE_VAULT_DIR` | `~/.vision-note/vault` | 自定义本地归档库根目录 |
| `OPENAI_API_KEY` / `OPENAI_BASE_URL` / `OPENAI_MODEL` | — | OpenAI 兼容接口（OpenAI / DeepSeek / OpenRouter / Qwen-VL / SiliconFlow） |
| `GEMINI_API_KEY` / `GEMINI_MODEL` | `gemini-2.5-flash` | Google Gemini 原生多模态接口 |
| `OLLAMA_HOST` / `OLLAMA_MODEL` | `http://127.0.0.1:11434` | 本地 Ollama 视觉模型 |
| `LMSTUDIO_BASE_URL` / `LMSTUDIO_MODEL` | `http://127.0.0.1:1234/v1` | 本地 LM Studio OpenAI 兼容服务 |

---

## 路线图（Roadmap）

- [x] **v1.0**：纯标准库无界面 MCP Server（`stdio` / `http`）、音频优先四阶段交叉验证、SQLite 检索、Obsidian 归档与阅后安全清理
- [x] **v1.1**：字幕去水分清洗、`selective` / `zero_vision` / `full` 三档视觉模式、连贯 `1→N` 图文排版、条件口诀、Mermaid + 零 CDN 深浅色自适应 SVG 流程图
- [x] **生态适配**：DeepSeek Harness (`dsh`) `cordis.patch.yml` 模板与豆包工作模式 `.zip` 一键打包工具
- [ ] 可选 npm `dsh.bundle` 轻量封装包，支持 `dsh plugin add` 一键安装并提交至社区目录
- [ ] HTTP MCP 内置可选 Bearer Token 鉴权中间件与更细粒度的字幕语言回退策略
- [ ] 更多垂直领域 Pattern 模板（医学病例、论文精读、代码评审录屏）

---

## 常见问题（FAQ）

<details>
<summary><b>Q1：没有配置任何 API Key 能用吗？</b></summary>

可以。默认 `agent-native` 模式由当前宿主 AI 智能体（Antigravity、Claude Code、Codex 等）通过 `vision_note_inspect_frames` 直接读取筛选出的 1–3 张真实原图并回填标注，不需要任何额外 Key。
</details>

<details>
<summary><b>Q2：为什么默认只推荐看 3 张原图，而不是 8 张全看？</b></summary>

本地 0 Token 阶段已结合画面切换与音频能量选出 8 张原图并全部嵌入最终文档；`selective` 模式下仅把得分最高的 3 张交给多模态模型核对板书/图表/代码，在保持高准确度的同时将视觉 Token 压低 `99.74%`。如遇板书极密集的短视频，可随时切到 `--vision-mode full`。
</details>

<details>
<summary><b>Q3：视频没有外挂字幕怎么办？</b></summary>

如果本地已安装 `faster-whisper` / `openai-whisper` 或配置了转写 API，可在调用时传 `--use-asr`（MCP 参数 `useAsr: true`）；无字幕且未开启 ASR 时，流水线仍会基于音频声学能量与静音段完成 `prosody_fallback` 抽帧归档。
</details>

<details>
<summary><b>Q4：执行清理命令会不会误删我自己的笔记和截图？</b></summary>

不会。`vision_note_cleanup_source` 只删除关联的原视频大文件，完整保留 `note.md`、`document.html`、`meta.json` 和 `images/` 下所有高清原图；若原视频不在托管 `sources/` 目录内，还必须显式传入 `confirmExternal: true` 才会执行删除。
</details>

---

## 运行单元测试

```bash
python -m unittest discover -s tests -v
```

## 合规与许可

- 本工具仅面向公开合法或个人拥有使用权的音视频资料学习归档。`yt-dlp` 默认携带 `--no-playlist`，避免误下载整套播放列表；遇登录墙或反机器人验证时会立即报错停止并提示用户本地处理，不提供任何绕过机制。
- 基于 [MIT License](LICENSE) 开源（Copyright © 2026 sincererg）。
