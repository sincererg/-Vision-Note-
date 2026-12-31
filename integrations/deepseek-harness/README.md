# DeepSeek Harness (`dsh`) 接入与市场提交指南

视界笔记（Vision-Note）通过纯 Python 3 标准库实现标准 MCP 服务，原生兼容 DeepSeek Harness (`dsh`) 的内置客户端插件 **`@deepseek-ai/dsh-mcp-client`**，支持 `stdio` 与 `streamable-http` 两种传输方式。

挂载完成后，DSH 会自动发现并注册 8 个工具（命名格式为 `mcp__<serverName>__<rawToolName>`）：

- `mcp__vision-note__vision_note_batch_archive`
- `mcp__vision-note__vision_note_inspect_frames`
- `mcp__vision-note__vision_note_commit_annotations`
- `mcp__vision-note__vision_note_search`
- `mcp__vision-note__vision_note_synthesize`
- `mcp__vision-note__vision_note_cleanup_source`
- `mcp__vision-note__vision_note_reanalyze`
- `mcp__vision-note__vision_note_status`

---

## 一、本地挂载方式（二选一）

### 方式 1：通过 `cordis.patch.yml` 挂载（推荐）

1. 在仓库根目录运行以下命令，自动生成带本机真实 Python 与 `mcp_server.py` 绝对路径的配置片段（输出到 `dist/vision-note-dsh.cordis.patch.yml` 并打印到终端）：

   ```bash
   python install.py --target dsh
   ```

   也可以直接复制本目录下的模板文件 [cordis.patch.yml](cordis.patch.yml)，手动替换其中的 `command` 与 `args` 路径占位符。

2. 将生成的 `- insert:` 配置块追加到你的 DSH Profile 补丁文件：
   - macOS / Linux：`~/.dsh/profiles/web/cordis.patch.yml`
   - Windows：`%USERPROFILE%\.dsh\profiles\web\cordis.patch.yml`

3. 重启或热重载 DSH 后，在对话中输入以下指令验证：

   > 调用 `vision_note_status` 检查视界笔记环境、视觉模式和归档库状态。

### 方式 2：通过 Web UI `Settings → MCP` 添加

如果你更习惯图形化配置，打开 DSH Web UI 的 **Settings → MCP**，新增一条 MCP 服务记录：

- **stdio 本地模式**：
  - Server Name：`vision-note`
  - Transport：`stdio`
  - Command：你的 Python 3.10+ 解释器路径（如 `python` 或 `C:/Users/.../python.exe`）
  - Args：`["/ABSOLUTE/PATH/TO/vision-note/vision_note/mcp_server.py"]`
- **Streamable HTTP 模式**：
  - 先启动服务：
    ```bash
    python /ABSOLUTE/PATH/TO/vision-note/vision_note/mcp_server.py --transport http --host 127.0.0.1 --port 8766
    ```
  - Server Name：`vision-note`
  - Transport：`streamable-http`
  - URL：`http://127.0.0.1:8766/mcp`

### 可选环境变量

在 `config.env` 中可按需覆盖（支持 `!!js process.env.VAR` 从宿主 Shell 注入，避免明文硬编码密钥）：

- `VISION_NOTE_VISION_MODE`：`selective`（默认，仅推荐 1–3 帧）| `zero_vision`（0 视觉 Token）| `full`
- `VISION_NOTE_MAX_VISION_FRAMES`：默认 `3`
- `VISION_NOTE_VAULT_DIR`：自定义归档库目录（默认 `~/.vision-note/vault`）
- `OPENAI_API_KEY` / `GEMINI_API_KEY`：默认 `agent-native` 模式无需填写

---

## 二、提交到 DSH 社区插件市场（让他人直接搜到并使用）

> **客观说明**：视界笔记当前核心形态是**纯 Python 标准库 MCP 服务**（零 Node.js 运行时依赖），因此开箱即通过 `@deepseek-ai/dsh-mcp-client` + `cordis.patch.yml` 挂载。若希望用户直接通过 `dsh plugin add` 安装并在社区目录被搜索到，可按以下两步推进：

### 1. 前置准备（仓库与可选 npm 壳包）

1. 在 GitHub 仓库 Settings → Topics 中添加 **`dsh-plugin`** 标签（便于社区索引器与注册表发现），确保仓库公开、包含清晰 README 与 MIT License、且创建时间 ≥ 1 天。
2. 如需支持 **`dsh plugin add <pkg>` 一键安装**：需额外发布一个轻量 npm 封装包（声明 `package.json` 中的 `dsh.bundle` 字段，并附带上述 `cordis.patch.yml` 调用 `@deepseek-ai/dsh-mcp-client` 拉起 Python `mcp_server.py`）。

### 2. 提交至 `awesome-dsh-plugin/awesome-dsh-plugin`

该精选列表要求提交单个 YAML 元数据文件（**不要**手动修改 README，合并后由 CI 自动重建）：

1. Fork [`awesome-dsh-plugin/awesome-dsh-plugin`](https://github.com/awesome-dsh-plugin/awesome-dsh-plugin)。
2. 新增文件 `data/plugins/sincererg__-Vision-Note-.yml`（命名规则：`<owner>__<repo>.yml`，双下划线分隔）：

   ```yaml
   url: https://github.com/sincererg/-Vision-Note-
   name: sincererg/-Vision-Note-
   category: tools
   description:
     en: Zero-UI, agent-native low-token video-to-note MCP server with transcript cleaning, selective real-frame inspection, and Obsidian/HTML export.
     zh: 零界面、AI 智能体原生的低 Token 视频归档 MCP 服务：本地字幕清洗、按需读图、连贯图文与 Mermaid/SVG 逻辑图。
   ```

3. 确认插件满足 `dsh plugin add` 可安装要求后，向 `main` 分支发起 Pull Request。

### 3. 提交至 `dshplugin-app/deepseek-harness-plugins`（`dshplugin.app`）

[`dshplugin-app/deepseek-harness-plugins`](https://github.com/dshplugin-app/deepseek-harness-plugins) 为 DSH Plugin Registry（`dshplugin.app`）背后的社区目录仓库：

- 给仓库打上 `dsh-plugin` / `deepseek-harness-plugins` Topic 便于自动抓取；
- 按该仓库贡献指南通过 PR 或注册表提交流程补充仓库地址、`dsh plugin --profile web add <package>` 安装命令及能力说明，通过审核后即可在目录中检索到。
