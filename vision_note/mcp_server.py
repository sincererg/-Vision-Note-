"""视界笔记 (Vision-Note) 通用标准 Model Context Protocol (MCP) 服务端。

零界面、纯 Python 3 标准库实现（零第三方依赖），双传输支持：
- --transport stdio（默认）：适配 Antigravity、Claude Code、Claude Desktop、Codex、Cursor、Windsurf、Cline
- --transport http ：适配远程 HTTP MCP 客户端（如 ChatGPT Connectors）

暴露 8 个核心工具与 3 个标准 Prompt 模板。
"""

import argparse
import importlib.util
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

PKG_ROOT = Path(__file__).resolve().parent.parent
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))

from vision_note import APP_NAME, __version__
from vision_note.asr import detect_asr_engines
from vision_note.ingest import find_ffmpeg_exe, find_node_bin
from vision_note.patterns import list_patterns, load_pattern
from vision_note.pipeline import archive_batch, archive_single
from vision_note.providers import normalize_points, probe_ollama, resolve_provider_config, resolve_vision_mode
from vision_note.vault import VisionNoteVault

SERVER_NAME = "vision-note"
SERVER_VERSION = __version__
DEFAULT_PROTOCOL_VERSION = "2024-11-05"


def _load_dotenv(env_path: Path) -> None:
    if not env_path.is_file():
        return
    for raw in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
            v = v[1:-1]
        if k and k not in os.environ:
            os.environ[k] = v


def _log(msg: str) -> None:
    print(f"[vision-note-mcp] {msg}", file=sys.stderr, flush=True)


TOOLS: List[Dict[str, Any]] = [
    {
        "name": "vision_note_batch_archive",
        "description": "【核心一键归档】接收 1–N 个本地视频路径、文件夹或公开在线 URL，自动执行「字幕优先 → 音频全文精读 → 零 Token 视听交叉验证（冲突优先信音频）→ 真实原图截取 → Obsidian 归档与带目录 HTML 生成」；≥2 篇时自动产出跨视频统一规律总文档。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "targets": {"type": "array", "items": {"type": "string"}, "description": "本地视频路径、文件夹或在线 URL 列表"},
                "pattern": {"type": "string", "description": "模板：auto | lecture | trading | tutorial | general，默认 auto"},
                "maxFrames": {"type": "integer", "description": "每个视频最多保留高价值原图帧数，默认 8"},
                "minGapSec": {"type": "integer", "description": "最小时间间隔秒数，默认 10"},
                "keywords": {"type": "array", "items": {"type": "string"}, "description": "可选优先关注的领域关键词"},
                "useAsr": {"type": "boolean", "description": "无字幕时是否调用本地/云端 Whisper"},
                "visionMode": {"type": "string", "enum": ["selective", "zero_vision", "full"], "description": "视觉读图策略：selective(默认仅1-3帧) | zero_vision(0视觉Token) | full(全帧)"},
                "maxVisionFrames": {"type": "integer", "description": "selective 模式下最多建议看图的帧数，默认 3"},
                "batchTitle": {"type": "string", "description": "可选：跨视频总文档标题"},
            },
            "required": ["targets"],
        },
    },
    {
        "name": "vision_note_inspect_frames",
        "description": "【零 Key 智能体模式】读取指定笔记中已截取的少量真实原图 .jpg 绝对路径、对应音频转写与 Pattern 提示模板，供宿主 AI 精读原图微细节。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "noteId": {"type": "string", "description": "笔记 ID"},
            },
            "required": ["noteId"],
        },
    },
    {
        "name": "vision_note_commit_annotations",
        "description": "提交宿主 AI 或用户修订后的微细节标注（名称、类型、知识脉络、坐标框、口述），自动重新渲染 note.md + document.html 并重建 SQLite 关键词索引。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "noteId": {"type": "string", "description": "笔记 ID"},
                "attentionPoints": {"type": "array", "items": {"type": "object"}, "description": "微细节标注列表"},
                "title": {"type": "string", "description": "可选：修改后的标题"},
                "keywords": {"type": "array", "items": {"type": "string"}, "description": "可选：更新后的关键词列表"},
                "coreTakeaways": {"type": "array", "items": {"type": "string"}, "description": "可选：一眼抓重点核心要点列表"},
                "executiveSummary": {"type": "string", "description": "可选：1-2 句全片主旨"},
                "narrativeFlow": {"type": "array", "items": {"type": "string"}, "description": "可选：1→N 连贯行文脉络"},
                "mnemonics": {"type": "array", "items": {"type": "string"}, "description": "可选：记忆口诀（仅确实有口诀时填写，没有留空）"},
                "logicDiagram": {"type": "object", "description": "可选：思维逻辑图 {nodes, edges} 或 mermaid 字符串"},
            },
            "required": ["noteId", "attentionPoints"],
        },
    },
    {
        "name": "vision_note_search",
        "description": "关键词优先 + 三段知识脉络（concept/practice/summary）检索本地视界笔记归档库。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "关键词、公式或标题"},
                "stage": {"type": "string", "enum": ["", "concept", "practice", "summary"], "description": "可选阶段筛选"},
                "limit": {"type": "integer", "description": "返回数量上限，默认 20"},
            },
        },
    },
    {
        "name": "vision_note_synthesize",
        "description": "对指定的多个 noteId 或按关键词命中记录生成一份「跨视频统一规律与方法论总文档」（synthesis.md + synthesis.html）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "noteIds": {"type": "array", "items": {"type": "string"}, "description": "笔记 ID 列表"},
                "query": {"type": "string", "description": "可选：若未传 noteIds，则按关键词检索合并"},
                "batchTitle": {"type": "string", "description": "总文档标题"},
            },
        },
    },
    {
        "name": "vision_note_cleanup_source",
        "description": "【阅后清理】安全删除指定笔记关联的原视频文件以释放磁盘空间，完整保留高清原图、note.md 与 document.html。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "noteIds": {"type": "array", "items": {"type": "string"}, "description": "待清理原视频的笔记 ID 列表"},
                "confirmExternal": {"type": "boolean", "description": "若原视频不在托管 sources/ 目录内，须显式传 true 确认"},
            },
            "required": ["noteIds"],
        },
    },
    {
        "name": "vision_note_reanalyze",
        "description": "对仍保留原视频的笔记更换 Pattern 模板、补充字幕或关键词并重新解析。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "noteId": {"type": "string", "description": "笔记 ID"},
                "pattern": {"type": "string", "description": "新模板（auto/lecture/trading/tutorial/general）"},
                "transcriptText": {"type": "string", "description": "可选：补充或修正的字幕/逐字稿"},
                "keywords": {"type": "array", "items": {"type": "string"}, "description": "可选：关注关键词"},
                "maxFrames": {"type": "integer", "description": "最大关键帧数"},
            },
            "required": ["noteId"],
        },
    },
    {
        "name": "vision_note_status",
        "description": "检查视界笔记环境状态：FFmpeg、yt-dlp、ASR 引擎、当前 AI 模型路由（agent-native/OpenAI/Gemini/Ollama/LM Studio）、Pattern 模板与归档库统计。",
        "inputSchema": {"type": "object", "properties": {}},
    },
]

PROMPTS: List[Dict[str, Any]] = [
    {
        "name": "archive_videos",
        "description": "一键将 1–N 个视频或链接归档为带真实原图的视界笔记，并在多视频时产出跨篇总结。",
        "arguments": [{"name": "targets", "description": "视频路径、文件夹或 URL（逗号或换行分隔）", "required": True}],
    },
    {
        "name": "refine_micro_details",
        "description": "零 Key 宿主智能体模式：精读已截取的真实原图 .jpg 帧并回填易忽略的微细节标注。",
        "arguments": [{"name": "noteId", "description": "待精修笔记 ID", "required": True}],
    },
    {
        "name": "search_and_synthesize",
        "description": "按关键词检索本地归档库并生成跨视频统一规律总文档。",
        "arguments": [{"name": "query", "description": "检索关键词", "required": True}],
    },
]


def _with_vault(fn):
    vault = VisionNoteVault()
    try:
        return fn(vault)
    finally:
        vault.close()


def _handle_tool(name: str, args: Dict[str, Any]) -> Tuple[Dict[str, Any], bool]:
    if name == "vision_note_status":
        cfg = resolve_provider_config()
        vmode, vmax = resolve_vision_mode()
        return _with_vault(
            lambda v: (
                {
                    "app": APP_NAME,
                    "version": SERVER_VERSION,
                    "provider": {"mode": cfg["mode"], "provider": cfg["provider"], "model": cfg["model"]},
                    "visionMode": {"mode": vmode, "maxVisionFrames": vmax},
                    "ollamaReachable": probe_ollama(),
                    "ffmpegAvailable": bool(find_ffmpeg_exe("ffmpeg")),
                    "ytDlpAvailable": importlib.util.find_spec("yt_dlp") is not None,
                    "nodeBin": find_node_bin(),
                    "asrEngines": detect_asr_engines(),
                    "patterns": list_patterns(),
                    "vault": v.stats(),
                },
                False,
            )
        )

    if name == "vision_note_batch_archive":
        targets = args.get("targets") or []
        if isinstance(targets, str):
            targets = [x.strip() for x in targets.splitlines() if x.strip()]
        if not targets:
            return {"error": "请提供非空 targets 列表。"}, True
        kws = args.get("keywords")
        if isinstance(kws, str):
            kws = [k.strip() for k in kws.split(",") if k.strip()]
        return _with_vault(
            lambda v: (
                archive_batch(
                    vault=v,
                    raw_targets=targets,
                    pattern=str(args.get("pattern") or "auto"),
                    max_frames=max(1, int(args.get("maxFrames") or 8)),
                    min_gap_sec=max(2, int(args.get("minGapSec") or 10)),
                    custom_keywords=kws if isinstance(kws, list) else None,
                    use_asr=bool(args.get("useAsr", False)),
                    batch_title=str(args.get("batchTitle") or ""),
                    vision_mode=args.get("visionMode"),
                    max_vision_frames=args.get("maxVisionFrames"),
                ),
                False,
            )
        )

    if name == "vision_note_inspect_frames":
        nid = str(args.get("noteId") or "").strip()
        if not nid:
            return {"error": "请提供 noteId。"}, True

        def _op(v: VisionNoteVault):
            note = v.get_note(nid)
            if not note:
                return {"error": f"未找到笔记：{nid}"}, True
            pat = str(note.get("pattern") or "general")
            imgs_dir = Path(note.get("imagesDir") or (Path(note["noteDir"]) / "images"))
            vmode = str(note.get("visionMode") or "selective")
            all_frames = [
                {
                    "frameIndex": i,
                    "timestamp": f.get("timestampLabel"),
                    "stage": f.get("stage"),
                    "alignment": f.get("alignment"),
                    "inspectRecommended": bool(f.get("inspectRecommended", i < 3)),
                    "speechSegment": f.get("speechSegment", ""),
                    "imagePath": str(imgs_dir / f["fileName"]) if f.get("fileName") else "",
                }
                for i, f in enumerate(note.get("frames") or [])
            ]
            recommended = [f for f in all_frames if f["inspectRecommended"]] if vmode != "zero_vision" else []
            ref_only = [f for f in all_frames if not f["inspectRecommended"]] if vmode != "zero_vision" else all_frames
            return {
                "noteId": nid,
                "title": note.get("title"),
                "pattern": pat,
                "visionMode": vmode,
                "patternPrompt": load_pattern(pat),
                "cleanedTranscript": note.get("transcript", ""),
                "textSavings": note.get("textSavings") or {},
                "recommendedInspectFrames": recommended,
                "referenceOnlyFrames": ref_only,
                "frames": all_frames,
                "instruction": (
                    "省 Token 原则：优先依据 cleanedTranscript 梳理 1→N 连贯脉络，仅打开 recommendedInspectFrames 中的少量真实原图 .jpg 核对画面。"
                    "小框标注规范：对实际查看的每一帧，在同一 frameIndex 下拆出 2–4 个紧贴局部元素的小框（如价格区、公式行、代码段、副图指标），严禁画整屏大框；未看图的参考帧设 bbox=null。"
                    "同时提供简洁的 frameSummary（截图内容）、keyPoints（要点说明）、frameTakeaway（本帧小结），仅视频确实有口诀时才写 mnemonic，补齐 executiveSummary、coreTakeaways、narrativeFlow 与 logicDiagram，完成后调用 vision_note_commit_annotations。"
                ),
            }, False

        return _with_vault(_op)

    if name == "vision_note_commit_annotations":
        nid = str(args.get("noteId") or "").strip()
        raw_pts = args.get("attentionPoints") or []
        if not nid or not isinstance(raw_pts, list):
            return {"error": "请提供 noteId 与 attentionPoints 数组。"}, True

        def _op(v: VisionNoteVault):
            existing = v.get_note(nid)
            if not existing:
                return {"error": f"未找到笔记：{nid}"}, True
            pts = normalize_points(raw_pts, existing.get("frames") or [])
            updated = v.commit_annotations(
                note_id=nid,
                attention_points=pts,
                title=args.get("title"),
                keywords=args.get("keywords"),
                core_takeaways=args.get("coreTakeaways"),
                executive_summary=args.get("executiveSummary"),
                narrative_flow=args.get("narrativeFlow"),
                mnemonics=args.get("mnemonics"),
                logic_diagram=args.get("logicDiagram"),
            )
            return {
                "noteId": updated["id"],
                "title": updated["title"],
                "pointCount": len(pts),
                "noteMarkdownPath": updated["noteMarkdownPath"],
                "noteHtmlPath": updated["noteHtmlPath"],
            }, False

        return _with_vault(_op)

    if name == "vision_note_search":
        return _with_vault(
            lambda v: (
                {
                    "items": v.search_notes(
                        query=str(args.get("query") or ""),
                        stage=str(args.get("stage") or ""),
                        limit=max(1, int(args.get("limit") or 20)),
                    ),
                    "vaultDir": str(v.root),
                },
                False,
            )
        )

    if name == "vision_note_synthesize":
        def _op(v: VisionNoteVault):
            nids = args.get("noteIds") or []
            if not nids:
                hits = v.search_notes(query=str(args.get("query") or ""), limit=20)
                nids = [h["id"] for h in hits]
            notes = [n for n in (v.get_note(i) for i in nids) if n]
            if len(notes) < 2:
                return {"error": "至少需要 2 篇归档笔记才能生成跨视频总文档。"}, True
            res = v.save_batch_synthesis(notes, batch_title=str(args.get("batchTitle") or ""))
            return {**res, "noteCount": len(notes)}, False

        return _with_vault(_op)

    if name == "vision_note_cleanup_source":
        nids = args.get("noteIds") or []
        if not nids:
            return {"error": "请提供 noteIds 列表。"}, True
        return _with_vault(lambda v: (v.cleanup_source_videos(nids, confirm_external=bool(args.get("confirmExternal", False))), False))

    if name == "vision_note_reanalyze":
        nid = str(args.get("noteId") or "").strip()
        if not nid:
            return {"error": "请提供 noteId。"}, True

        def _op(v: VisionNoteVault):
            old = v.get_note(nid)
            if not old:
                return {"error": f"未找到笔记：{nid}"}, True
            vp = str(old.get("sourceVideoPath") or "").strip()
            if not vp or not Path(vp).is_file():
                return {"error": "原视频已删除或不可访问，无法重新解析。"}, True
            saved = archive_single(
                vault=v,
                target_kind="local_video",
                target_value=vp,
                pattern=str(args.get("pattern") or old.get("pattern") or "auto"),
                transcript_text=str(args.get("transcriptText") or old.get("transcript") or ""),
                max_frames=int(args.get("maxFrames") or 8),
                custom_keywords=args.get("keywords") or old.get("keywords") or None,
                note_id=nid,
            )
            return saved, False

        return _with_vault(_op)

    return {"error": f"未知工具：{name}"}, True


def _handle_jsonrpc(req: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    method = req.get("method")
    req_id = req.get("id")
    params = req.get("params") or {}
    if req_id is None:
        return None
    try:
        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": params.get("protocolVersion") or DEFAULT_PROTOCOL_VERSION,
                    "capabilities": {"tools": {"listChanged": False}, "prompts": {"listChanged": False}},
                    "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                },
            }
        if method == "ping":
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
        if method == "tools/call":
            payload, is_err = _handle_tool(str(params.get("name") or ""), params.get("arguments") or {})
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}],
                    "isError": is_err,
                },
            }
        if method == "prompts/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"prompts": PROMPTS}}
        if method == "prompts/get":
            pname = str(params.get("name") or "")
            pargs = params.get("arguments") or {}
            if pname == "archive_videos":
                msg = (
                    f"请使用视界笔记（vision-note）MCP 工具一键归档：{pargs.get('targets', '')}。\n"
                    "1. 调用 vision_note_batch_archive；\n"
                    "2. 若返回 needsAgentInspection=true，对每篇调用 vision_note_inspect_frames，仅查看筛选出的真实原图 .jpg 标注易忽略细节，再调用 vision_note_commit_annotations；\n"
                    "3. 直接向我交付可点击的 note.md、document.html 与 synthesis.md（如 ≥2 篇），并询问我满意后是否清理原视频。"
                )
            elif pname == "refine_micro_details":
                msg = f"请调用 vision_note_inspect_frames(noteId='{pargs.get('noteId', '')}') 查看真实原图，补充易忽略细节标注并调用 vision_note_commit_annotations。"
            elif pname == "search_and_synthesize":
                msg = f"请调用 vision_note_search(query='{pargs.get('query', '')}') 检索相关笔记，再调用 vision_note_synthesize 生成跨视频总文档。"
            else:
                return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": f"未知模板：{pname}"}}
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"description": pname, "messages": [{"role": "user", "content": {"type": "text", "text": msg}}]},
            }
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"不支持的方法：{method}"}}
    except Exception as err:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"content": [{"type": "text", "text": json.dumps({"error": str(err)}, ensure_ascii=False)}], "isError": True},
        }


def run_stdio() -> None:
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    for line in sys.stdin:
        raw = line.strip()
        if not raw:
            continue
        try:
            req = json.loads(raw)
        except json.JSONDecodeError as err:
            sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(err)}}) + "\n")
            sys.stdout.flush()
            continue
        resp = _handle_jsonrpc(req)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()


class _HttpHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args: Any) -> None:
        _log(f"HTTP {fmt % args}")

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self) -> None:
        if self.path.rstrip("/") == "/health":
            body = json.dumps({"ok": True, "server": SERVER_NAME, "version": SERVER_VERSION}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.end_headers()

    def do_POST(self) -> None:
        if self.path.rstrip("/") != "/mcp":
            self.send_response(404)
            self.end_headers()
            return
        length = int(self.headers.get("Content-Length", "0") or 0)
        raw = self.rfile.read(length) if length > 0 else b"{}"
        req = json.loads(raw.decode("utf-8"))
        resp = _handle_jsonrpc(req)
        if resp is None:
            self.send_response(202)
            self.end_headers()
            return
        body = json.dumps(resp, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main() -> None:
    _load_dotenv(PKG_ROOT / ".env")
    parser = argparse.ArgumentParser(description="视界笔记 (Vision-Note) 无界面通用 MCP 服务")
    parser.add_argument("--transport", choices=["stdio", "http"], default="stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()
    if args.transport == "http":
        srv = ThreadingHTTPServer((args.host, args.port), _HttpHandler)
        _log(f"Streamable HTTP MCP: http://{args.host}:{args.port}/mcp")
        try:
            srv.serve_forever()
        finally:
            srv.server_close()
    else:
        run_stdio()


if __name__ == "__main__":
    main()
