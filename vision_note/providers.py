"""统一多模型路由层（纯 Python 3 标准库，零依赖）。

支持 5 种运行模式：
1. agent-native（默认，0 额外 API Key）：把精选的少量真实原图 .jpg 交给宿主 AI 智能体（Antigravity / Claude Code / Codex）精读标注。
2. openai       ：OpenAI / DeepSeek / OpenRouter / 通义千问 Qwen-VL / SiliconFlow 等兼容接口。
3. gemini       ：Google Gemini 原生多模态接口。
4. ollama       ：本地 Ollama（默认 http://localhost:11434/v1，自动探测）。
5. lmstudio     ：本地 LM Studio（默认 http://localhost:1234/v1）。
"""

import base64
import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

from .attention import _clean_mnemonic_text, _sanitize_mermaid_label, build_logic_diagram
from .patterns import load_pattern

VALID_KINDS = {"problem", "step", "mark", "speech"}
VALID_STAGES = {"concept", "practice", "summary"}
VALID_VISION_MODES = {"selective", "zero_vision", "full"}


def resolve_vision_mode(vision_mode: Optional[str] = None, max_vision_frames: Optional[int] = None) -> tuple[str, int]:
    mode = str(vision_mode or os.getenv("VISION_NOTE_VISION_MODE") or "selective").strip().lower()
    if mode not in VALID_VISION_MODES:
        mode = "selective"
    raw_max = max_vision_frames if max_vision_frames is not None else os.getenv("VISION_NOTE_MAX_VISION_FRAMES", "3")
    try:
        cap = max(0, int(raw_max))
    except (TypeError, ValueError):
        cap = 3
    if mode == "zero_vision":
        cap = 0
    elif mode == "selective" and cap <= 0:
        cap = 3
    return mode, cap


def probe_ollama(base_url: Optional[str] = None, timeout: float = 0.8) -> bool:
    url = (base_url or os.getenv("OLLAMA_HOST") or "http://127.0.0.1:11434").rstrip("/")
    try:
        with urllib.request.urlopen(f"{url}/api/tags", timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def resolve_provider_config() -> Dict[str, Any]:
    pref = os.getenv("VISION_NOTE_PROVIDER", "auto").strip().lower() or "auto"
    openai_key = os.getenv("OPENAI_API_KEY", "").strip()
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    ollama_host = (os.getenv("OLLAMA_HOST") or "http://127.0.0.1:11434").rstrip("/")
    ollama_model = os.getenv("OLLAMA_MODEL", "").strip()
    lmstudio_base = (os.getenv("LMSTUDIO_BASE_URL") or "http://127.0.0.1:1234/v1").rstrip("/")
    lmstudio_model = os.getenv("LMSTUDIO_MODEL", "").strip()

    if pref == "agent-native":
        return {"mode": "agent-native", "provider": "agent-native", "model": "host-agent-vision"}

    if pref in ("openai", "auto") and openai_key:
        return {
            "mode": "live",
            "provider": "openai",
            "apiKey": openai_key,
            "baseUrl": (os.getenv("OPENAI_BASE_URL") or "https://api.openai.com/v1").rstrip("/"),
            "model": os.getenv("OPENAI_MODEL") or "gpt-4o-mini",
        }
    if pref in ("gemini", "auto") and gemini_key:
        return {
            "mode": "live",
            "provider": "gemini",
            "apiKey": gemini_key,
            "baseUrl": (os.getenv("GEMINI_BASE_URL") or "https://generativelanguage.googleapis.com/v1beta").rstrip("/"),
            "model": os.getenv("GEMINI_MODEL") or "gemini-2.5-flash",
        }
    if pref == "ollama" or (pref == "auto" and ollama_model and probe_ollama(ollama_host)):
        return {
            "mode": "live",
            "provider": "ollama",
            "apiKey": "ollama",
            "baseUrl": f"{ollama_host}/v1",
            "model": ollama_model or "llama3.2-vision",
        }
    if pref == "lmstudio" and lmstudio_model:
        return {
            "mode": "live",
            "provider": "lmstudio",
            "apiKey": "lm-studio",
            "baseUrl": lmstudio_base,
            "model": lmstudio_model,
        }
    return {"mode": "agent-native", "provider": "agent-native", "model": "host-agent-vision"}


def _extract_json(text: str) -> Dict[str, Any]:
    raw = (text or "").strip()
    m = re.search(r"```(?:json)?\s*([\s\S]*?)```", raw)
    if m:
        raw = m.group(1).strip()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        s, e = raw.find("{"), raw.rfind("}")
        if s >= 0 and e > s:
            return json.loads(raw[s : e + 1])
        raise RuntimeError("模型未返回合法 JSON 标注结果。")


def _clean_bbox(raw: Any) -> Optional[List[float]]:
    if not isinstance(raw, list) or len(raw) != 4:
        return None
    vals = []
    for v in raw:
        try:
            vals.append(max(0.0, min(1.0, float(v))))
        except (TypeError, ValueError):
            return None
    x1, y1, x2, y2 = vals
    if x1 > x2:
        x1, x2 = x2, x1
    if y1 > y2:
        y1, y2 = y2, y1
    if x2 - x1 < 0.02:
        x2 = min(1.0, x1 + 0.02)
    if y2 - y1 < 0.02:
        y2 = min(1.0, y1 + 0.02)
    return [round(x1, 4), round(y1, 4), round(x2, 4), round(y2, 4)]


def normalize_points(raw_points: Any, frames: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not isinstance(raw_points, list):
        return []
    fcnt = max(1, len(frames))
    out: List[Dict[str, Any]] = []
    for raw in raw_points[:36]:
        if not isinstance(raw, dict):
            continue
        idx = len(out) + 1
        try:
            fidx = max(0, min(fcnt - 1, int(raw.get("frameIndex", 0))))
        except (TypeError, ValueError):
            fidx = 0
        kind = str(raw.get("kind") or "step").strip().lower()
        if kind not in VALID_KINDS:
            kind = "step"
        stage = str(raw.get("stage") or "").strip().lower()
        if stage not in VALID_STAGES:
            stage = "concept" if kind == "problem" else ("summary" if kind == "speech" else "practice")
        kws = [str(k).strip() for k in (raw.get("keywords") or []) if str(k).strip()][:6]
        fr = frames[fidx] if fidx < len(frames) else {}
        raw_kps = raw.get("keyPoints")
        if isinstance(raw_kps, list):
            key_points = [str(k).strip() for k in raw_kps if str(k).strip()][:6]
        elif isinstance(raw_kps, str) and raw_kps.strip():
            key_points = [raw_kps.strip()[:200]]
        else:
            key_points = []
        frame_summary = str(raw.get("frameSummary") or raw.get("boardText") or "").strip()[:260]
        frame_takeaway = str(raw.get("frameTakeaway") or "").strip()[:140]
        context_bridge = str(raw.get("contextBridge") or "").strip()[:280]
        mnemonic = _clean_mnemonic_text(raw.get("mnemonic"))[:160]
        out.append(
            {
                "id": idx,
                "frameIndex": fidx,
                "timestamp": str(raw.get("timestamp") or fr.get("timestampLabel") or "00:00").strip(),
                "kind": kind,
                "stage": stage,
                "alignment": str(raw.get("alignment") or fr.get("alignment") or "confirmed"),
                "keywords": kws,
                "bbox": _clean_bbox(raw.get("bbox")),
                "title": re.sub(r"\s+", " ", str(raw.get("title") or f"节点 {idx}")).strip()[:28],
                "frameSummary": frame_summary,
                "frameTakeaway": frame_takeaway,
                "keyPoints": key_points,
                "mnemonic": mnemonic,
                "contextBridge": context_bridge,
                "boardText": str(raw.get("boardText") or frame_summary).strip()[:240],
                "drawnMark": str(raw.get("drawnMark") or ("；".join(key_points) if key_points else "")).strip()[:220],
                "speechNote": str(raw.get("speechNote") or context_bridge or fr.get("speechSegment") or "").strip()[:280],
                "summary": str(raw.get("summary") or "").strip()[:100],
                "enabled": bool(raw.get("enabled", True)),
            }
        )
    return out


def normalize_logic_diagram(raw_diagram: Any, points: List[Dict[str, Any]], title: str = "") -> Dict[str, Any]:
    """校验并标准化逻辑图结构，缺失或不合法时自动从时间序节点生成 Mermaid flowchart。"""
    if isinstance(raw_diagram, str) and "flowchart" in raw_diagram.lower():
        clean_mm = raw_diagram.strip()
        fallback = build_logic_diagram(points, title=title)
        fallback["mermaid"] = clean_mm
        return fallback

    if isinstance(raw_diagram, dict):
        raw_nodes = raw_diagram.get("nodes") or []
        raw_edges = raw_diagram.get("edges") or []
        nodes: List[Dict[str, str]] = []
        valid_ids = set()
        for idx, rn in enumerate(raw_nodes[:16], start=1):
            if not isinstance(rn, dict):
                continue
            nid = re.sub(r"[^A-Za-z0-9_]", "", str(rn.get("id") or f"N{idx}")) or f"N{idx}"
            if nid in valid_ids:
                nid = f"{nid}_{idx}"
            valid_ids.add(nid)
            lbl = _sanitize_mermaid_label(str(rn.get("label") or f"节点 {idx}"), max_len=28)
            st = str(rn.get("stage") or "practice").strip().lower()
            if st not in VALID_STAGES:
                st = "practice"
            nodes.append({"id": nid, "label": lbl, "stage": st})

        if nodes:
            edges: List[Dict[str, str]] = []
            for re_item in raw_edges[:24]:
                if not isinstance(re_item, dict):
                    continue
                src = re.sub(r"[^A-Za-z0-9_]", "", str(re_item.get("from") or ""))
                dst = re.sub(r"[^A-Za-z0-9_]", "", str(re_item.get("to") or ""))
                if src in valid_ids and dst in valid_ids and src != dst:
                    lbl = _sanitize_mermaid_label(str(re_item.get("label") or ""), max_len=16) if re_item.get("label") else ""
                    edges.append({"from": src, "to": dst, "label": lbl})
            if not edges and len(nodes) >= 2:
                edges = [{"from": nodes[i]["id"], "to": nodes[i + 1]["id"], "label": ""} for i in range(len(nodes) - 1)]
            lines = ["flowchart TD"]
            for n in nodes:
                lines.append(f'    {n["id"]}["{n["label"]}"]')
            for e in edges:
                if e["label"]:
                    lines.append(f'    {e["from"]} -->|"{e["label"]}"| {e["to"]}')
                else:
                    lines.append(f'    {e["from"]} --> {e["to"]}')
            return {"nodes": nodes, "edges": edges, "mermaid": "\n".join(lines)}

    return build_logic_diagram(points, title=title)


def _build_prompt(pattern_name: str, frames: List[Dict[str, Any]], transcript: str) -> tuple[str, str]:
    pattern_doc = load_pattern(pattern_name)
    system = (
        f"{pattern_doc}\n\n"
        "请只输出一个合法 JSON 对象，字段如下：\n"
        "{\n"
        '  "executiveSummary": "1~2句概括全片核心内容",\n'
        '  "coreTakeaways": ["要点1", "要点2", "要点3"],\n'
        '  "mnemonics": ["仅当视频确实出现口诀时填写，没有请留空数组 []"],\n'
        '  "narrativeFlow": ["[00:12] 1→2→…→N 连贯推进说明"],\n'
        '  "logicDiagram": {"nodes":[{"id":"N1","label":"简洁节点","stage":"concept"}],"edges":[{"from":"N1","to":"N2","label":""}]},\n'
        '  "attentionPoints": [{"id":1,"frameIndex":0,"timestamp":"00:12","kind":"problem","stage":"concept",'
        '"keywords":["词1"],"bbox":[0.06,0.16,0.34,0.28],"title":"12字内要点标题",'
        '"frameSummary":"概括整张截图内容","frameTakeaway":"一句话本帧小结（可只在同帧首条填写）",'
        '"keyPoints":["精准说明该小框里的关键点"],"mnemonic":"没有口诀就填空字符串",'
        '"contextBridge":"与前后帧的衔接说明","summary":"一句话小结"}]\n'
        "}\n"
        "标注框硬性要求：对实际看图的每一帧（inspect=true），请在同一 frameIndex 下拆出 2–4 个互不重叠、紧贴局部元素（如价格/指标栏、关键公式、报错行、K线区间、副图 MACD）的小框，严禁画一个覆盖整屏的大框；未看图的参考帧一律将 bbox 设为 null。"
    )
    frame_lines = [
        f"- frameIndex={i}, timestamp={f.get('timestampLabel', '00:00')}, inspect={bool(f.get('inspectRecommended', False))}, alignment={f.get('alignment', 'confirmed')}, speech={f.get('speechSegment', '')[:160]}"
        for i, f in enumerate(frames)
    ]
    user = "关键帧列表（按时间顺序 1→N 整理）：\n" + "\n".join(frame_lines)
    if transcript:
        user += f"\n\n清洗后全文转写参考（截取前 6000 字）：\n{transcript[:6000]}"
    return system, user


def _call_openai_compat(frames_to_send: List[Dict[str, Any]], system: str, user: str, cfg: Dict[str, Any]) -> str:
    content: List[Dict[str, Any]] = [{"type": "text", "text": user}]
    for f in frames_to_send:
        img_p = Path(str(f.get("imagePath") or ""))
        if not img_p.is_file():
            continue
        b64 = base64.b64encode(img_p.read_bytes()).decode("ascii")
        content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}})

    body = json.dumps(
        {
            "model": cfg["model"],
            "temperature": 0.1,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": content},
            ],
        },
        ensure_ascii=False,
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{cfg['baseUrl']}/chat/completions",
        data=body,
        headers={
            "Authorization": f"Bearer {cfg['apiKey']}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return str(data["choices"][0]["message"]["content"])


def _call_gemini(frames_to_send: List[Dict[str, Any]], system: str, user: str, cfg: Dict[str, Any]) -> str:
    parts: List[Dict[str, Any]] = [{"text": f"{system}\n\n{user}"}]
    for f in frames_to_send:
        img_p = Path(str(f.get("imagePath") or ""))
        if not img_p.is_file():
            continue
        b64 = base64.b64encode(img_p.read_bytes()).decode("ascii")
        parts.append({"inline_data": {"mime_type": "image/jpeg", "data": b64}})

    body = json.dumps(
        {"contents": [{"parts": parts}], "generationConfig": {"temperature": 0.1}},
        ensure_ascii=False,
    ).encode("utf-8")
    url = f"{cfg['baseUrl']}/models/{cfg['model']}:generateContent?key={cfg['apiKey']}"
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return str(data["candidates"][0]["content"]["parts"][0]["text"])


def analyze_frames_with_provider(
    frames: List[Dict[str, Any]],
    transcript: str,
    pattern_name: str = "general",
    vision_mode: Optional[str] = None,
    max_vision_frames: Optional[int] = None,
) -> Dict[str, Any]:
    cfg = resolve_provider_config()
    eff_mode, eff_max = resolve_vision_mode(vision_mode, max_vision_frames)
    if eff_mode == "zero_vision":
        frames_to_send: List[Dict[str, Any]] = []
    elif eff_mode == "full":
        frames_to_send = list(frames)
    else:
        frames_to_send = [f for f in frames if f.get("inspectRecommended")]
        if not frames_to_send and frames:
            frames_to_send = frames[: min(eff_max, len(frames))]

    if cfg["mode"] == "agent-native":
        return {
            "mode": "agent-native",
            "provider": "agent-native",
            "model": "host-agent-vision",
            "visionMode": eff_mode,
            "inspectedFrameCount": len(frames_to_send),
            "needsAgentInspection": True,
            "attentionPoints": [],
            "executiveSummary": "",
            "coreTakeaways": [],
            "narrativeFlow": [],
            "mnemonics": [],
            "logicDiagram": None,
        }

    system, user = _build_prompt(pattern_name, frames, transcript)
    if cfg["provider"] == "gemini":
        raw_text = _call_gemini(frames_to_send, system, user, cfg)
    else:
        raw_text = _call_openai_compat(frames_to_send, system, user, cfg)
    payload = _extract_json(raw_text)
    points = normalize_points(payload.get("attentionPoints") or payload.get("items"), frames)
    mnemonics = [_clean_mnemonic_text(m) for m in (payload.get("mnemonics") or [])]
    mnemonics = [m for m in mnemonics if m]
    narrative = [str(x).strip() for x in (payload.get("narrativeFlow") or []) if str(x).strip()]
    takeaways = [str(x).strip() for x in (payload.get("coreTakeaways") or []) if str(x).strip()]
    exec_sum = str(payload.get("executiveSummary") or "").strip()
    diagram = normalize_logic_diagram(payload.get("logicDiagram"), points)
    return {
        "mode": "live",
        "provider": cfg["provider"],
        "model": cfg["model"],
        "visionMode": eff_mode,
        "inspectedFrameCount": len(frames_to_send),
        "needsAgentInspection": False,
        "attentionPoints": points,
        "executiveSummary": exec_sum,
        "coreTakeaways": takeaways,
        "narrativeFlow": narrative,
        "mnemonics": mnemonics,
        "logicDiagram": diagram,
    }
