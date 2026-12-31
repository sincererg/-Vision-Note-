# WorkBuddy 接入指南（腾讯 WorkBuddy / CodeBuddy）

`vision-note`（「视界笔记」）已兼容腾讯 **WorkBuddy** 的两大扩展标准：**Agent Skill（`SKILL.md`）** 与 **MCP Server（`mcp.json`）**。

## 一、一键安装 Skill + 生成配置

```bash
# 安装 Skill 到 ~/.workbuddy/skills/vision-note 并打印 ~/.workbuddy/mcp.json 配置片段
python install.py --target workbuddy
```

## 二、挂载 MCP 服务

将生成的 `mcpServers` 配置合并到以下任一位置（或在 WorkBuddy 客户端 **「专家·技能·连接器 → MCP 配置」** 中粘贴）：

- **Windows 用户级**：`%USERPROFILE%\.workbuddy\mcp.json`
- **macOS / Linux 用户级**：`~/.workbuddy/mcp.json`（国际版可能为 `~/.workbuddy-ai/mcp.json`）
- **项目级**：`<项目根目录>/.workbuddy/mcp.json`（或 `.codebuddy/skills/`）

```json
{
  "mcpServers": {
    "vision-note": {
      "type": "stdio",
      "command": "C:/path/to/python.exe",
      "args": ["C:/path/to/vision-note/vision_note/mcp_server.py"]
    }
  }
}
```

> 保存后，在 WorkBuddy 的 MCP / 连接器列表中点击启用或 **「信任（Trust）」** 即可生效。

## 三、在对话中直接使用

直接发视频路径、文件夹或公开链接给 WorkBuddy：

- 「帮我把这段视频归档成视界笔记，标出每帧要点和小结，并输出思维逻辑图」
- 「按关键词检索我的视界笔记归档库，并汇总跨视频规律」
- 「这份笔记看完很满意，帮我清理原视频释放空间」
