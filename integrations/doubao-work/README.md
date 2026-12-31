# 豆包工作模式（Doubao Work）接入指南

视界笔记（Vision-Note）支持通过 **「Skill 技能包 (.zip) + 自定义 Streamable HTTP MCP 连接器」** 接入豆包电脑端工作模式（**插件·技能·伙伴**），实现在聊天框里通过 `/` 或自然语言直接归档视频、检索笔记和生成跨篇总文档。

---

## 一、一键打包 Skill `.zip`

在仓库根目录执行：

```bash
python install.py --build-doubao-zip
```

产物路径：`dist/vision-note-doubao-skill.zip`（纯 Python 标准库 `zipfile` 打包，`dist/` 已加入 `.gitignore`，不会污染 Git 仓库）。

> **目录规范说明**：豆包及兼容 Agent Skills 规范的平台在解压时会在**压缩包根目录**直接查找 `SKILL.md`。上述命令已将 `SKILL.md` 置于 `.zip` 根目录，并与 `vision_note/` 核心目录平级打包（自动剔除 `__pycache__`、`.env`、`*.pyc`、`*.mp4` 等无关文件），避免因多套一层文件夹导致“未找到 SKILL.md”。

```text
vision-note-doubao-skill.zip
├── SKILL.md
└── vision_note/
    ├── __init__.py
    ├── mcp_server.py
    ├── ...
    └── patterns/
```

---

## 二、在豆包工作模式导入技能

1. 打开豆包电脑端，进入左侧栏 **「插件·技能·伙伴」**（部分版本显示为「连接器·技能·伙伴」）。
2. 切换到 **「我的技能」** 标签页，点击右上角 **「新建」 → 「上传技能」**。
3. 拖入或选择刚生成的 `dist/vision-note-doubao-skill.zip`。
4. 上传完成后确认解析出的技能名称为 `vision-note`、描述为中文且无乱码（UTF-8）。

---

## 三、启动 Streamable HTTP MCP 并新建自定义连接器

### 1. 启动本地 MCP HTTP 服务

```bash
python vision_note/mcp_server.py --transport http --host 127.0.0.1 --port 8766
```

启动后可访问健康检查地址确认服务正常：

```text
http://127.0.0.1:8766/health
# 期望返回：{"ok": true, "server": "vision-note", "version": "1.1.0"}
```

MCP Streamable HTTP 端点为：

```text
http://127.0.0.1:8766/mcp
```

> **安全与网络提示**：内置 HTTP 服务默认仅监听本机 `127.0.0.1`，且**不包含内置 TLS 或 Bearer Token 鉴权**。若豆包工作模式运行在云端或要求 HTTPS 端点，请通过受控的 HTTPS 反向代理 / 内网穿透网关暴露 `/mcp`，并在网关层配置 `Authorization: Bearer <YOUR_TOKEN>` 鉴权，**切勿**将无鉴权服务直接暴露到公网。

### 2. 新建自定义连接器

1. 回到 **「插件·技能·伙伴」**，点击右上角 **「＋ 添加 / 新建」 → 「新建自定义连接器」**。
2. 填写以下配置：
   - **服务器名称**：`vision-note`
   - **传输类型**：`Streamable HTTP`（或 `HTTP`）
   - **服务器 URL**：
     - 本地支持直连时：`http://127.0.0.1:8766/mcp`
     - 经 HTTPS 网关暴露时：`https://<你的域名>/mcp`
   - **自定义 Headers**（若网关启用了鉴权）：键填 `Authorization`，值填 `Bearer <YOUR_TOKEN>`
3. 保存并测试连接，确认能拉取到 8 个 `vision_note_*` 工具。

---

## 四、在对话中调用

完成导入与连接后，在豆包工作模式中通过 `/`、`@` 或直接发自然语言即可调用：

- **检查环境**：
  > 调用 `vision_note_status`，检查 FFmpeg、视觉模式和当前归档库统计。
- **一键归档视频**：
  > 用视界笔记把 `"D:\videos\lesson01.mp4"` 归档成带重点速览、连贯图文和逻辑图的笔记；如果只是纯口播，用 `zero_vision` 模式省 Token。
- **跨视频检索与合并**：
  > 搜索我的视界笔记里关于「嵌套if」的记录，并合并生成一份跨视频规律总文档。

---

## 五、关于公开商店上架

- **个人与团队自用**：按上方步骤即可在本地客户端导入 `.zip` 技能与自定义连接器，无需等待商店审核。
- **官方公开商店上架**：如需让所有豆包用户在官方公开插件/技能商店直接搜索并一键安装，需走**豆包开放平台 / 企业管理后台**的插件提审与安全审核流程（通常要求公开合规的 HTTPS 服务端、鉴权与隐私说明）。本项目当前仅提供本地自部署与标准接入套件，不代表已在官方公开商店上架。
