---
name: vision-note
description: 视界笔记（Vision-Note）无界面 AI 智能体原生视频归档技能（v1.1）：用户只需直接拖入 1–N 个视频文件、文件夹或发送视频链接，即可后台自动完成字幕清洗、零 Token 视听交叉验证（冲突优先信任音频）、按需精读少量真实原图，并输出「一眼抓重点 + 1→N 连贯图文 + 条件口诀 + Mermaid/离线 SVG 思维逻辑图」的 Obsidian Markdown 与单文件 HTML；多视频自动生成跨篇规律总文档，看完后可一键安全删除原视频。
---

# 视界笔记（Vision-Note）v1.1 工作流

**零界面原则：不要求用户启动任何网页服务或桌面软件，直接在当前聊天界面一键交付最终文档！**

## 标准执行步骤

1. **批量归档**：用户发送 1–N 个视频路径、文件夹或公开 URL 时，直接调用 `vision_note_batch_archive`。
   - 默认 `visionMode="selective"`（`maxVisionFrames=3`），先本地清洗口播/滚动字幕（去重重叠行、剔除口语停顿词）并做零 Token 视听交叉验证。
   - 纯口播且无需核对屏幕代码/图表时，可传 `visionMode="zero_vision"`（**0 视觉 Token**，原图仍由 FFmpeg 按时间戳截取插入文档）。
   - 单条失败（如遇到登录/反机器人验证）会如实记录错误并继续处理其余视频，绝不绕过平台验证。
2. **零 Key 按需精读（当 `needsAgentInspection=true`）**：
   - 调用 `vision_note_inspect_frames(noteId)`，优先通读 `cleanedTranscript` 梳理全片 `1→N` 脉络；
   - **仅打开 `recommendedInspectFrames` 中的少量真实原图 `.jpg`**（通常 1–3 张，而非全部 8 张），大幅降低 Token 消耗；
   - 按 v1.1 高可读格式整理并调用 `vision_note_commit_annotations`：
     - `executiveSummary` + `coreTakeaways`（一眼抓重点）
     - **单帧多点小框标注**：对实际看图的每一帧，在同一 `frameIndex` 下拆出 **2–4 个紧贴局部元素的小框**（如标题/数值栏、关键代码行、公式、副图指标），严禁画整屏大框；未看图的参考帧 `bbox` 设 `null`；同时填好 `frameSummary`（截图内容）、`keyPoints`（旁侧要点说明）、`frameTakeaway`（本帧小结）、`contextBridge`（衔接说明）与 `mnemonic`（**仅视频确实有口诀时才写，没有就留空**）
     - `narrativeFlow`（`1→N` 连贯行文脉络）+ `logicDiagram`（`{nodes, edges}` 或 Mermaid flowchart）
3. **直接交付成果**：向用户输出每篇可点击的 `note.md` 与 `document.html` 路径（≥2 篇同时交付 `synthesis.md` 与 `synthesis.html`），并汇报真实 `tokenSavedPercent` 与 `textSavedPercent`。
4. **阅后询问清理**：主动询问用户看完是否满意——
   - 满意 → 用户确认后调用 `vision_note_cleanup_source` 仅删除原视频源文件释放空间（保留高清原图与文档）。
   - 不满意 → 调用 `vision_note_reanalyze` 或 `vision_note_commit_annotations` 修改重出。

## 关键词检索与跨视频复用

- 用户想回顾某个知识点时，调用 `vision_note_search(query, stage)`（优先关键词 + `concept`/`practice`/`summary` 三段脉络）。
- 用户想合并历史笔记时，调用 `vision_note_synthesize` 生成跨视频统一规律总文档。
