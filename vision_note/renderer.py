"""视界笔记文档渲染器 v1.1：一眼抓重点 + 单帧多点小框标注 & 旁侧要点小结 + 连贯 1→N 脉络 + 条件口诀 + Mermaid/离线 SVG 思维逻辑图。"""

import base64
import html
import mimetypes
import re
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .attention import (
    _clean_mnemonic_text,
    _sanitize_mermaid_label,
    _timestamp_to_sec,
    build_logic_diagram,
    build_narrative_flow,
)

STAGE_BADGE_LABELS = {"concept": "概念", "practice": "推演", "summary": "总结"}
KIND_COLORS = {"problem": "#2563eb", "step": "#16a34a", "mark": "#d97706", "speech": "#7c3aed"}
STAGE_COLORS = {"concept": "#2563eb", "practice": "#16a34a", "summary": "#7c3aed"}
PIN_PALETTE = ["#2563eb", "#16a34a", "#d97706", "#7c3aed", "#e11d48", "#0891b2"]
CIRCLED_NUMS = ["①", "②", "③", "④", "⑤", "⑥", "⑦", "⑧", "⑨", "⑩"]
MAX_OVERLAY_AREA = 0.62
VISION_MODE_LABELS = {
    "selective": "按需抽帧精读",
    "zero_vision": "纯文本零视觉 Token",
    "full": "全帧精读",
}
_LEGACY_PREFIX_RE = re.compile(
    r"^(?:隐蔽限定条件|隐蔽细节|极易踩坑双错点|易忽略细节|细节关注|细节)[：:\s]*"
)


def _clean_mnemonic(val: Any) -> str:
    return _clean_mnemonic_text(val)


def _strip_legacy_label(text: str) -> str:
    return _LEGACY_PREFIX_RE.sub("", str(text or "").strip()).strip()


def _pin_badge_text(num: int) -> str:
    return CIRCLED_NUMS[num - 1] if 1 <= num <= len(CIRCLED_NUMS) else f"({num})"


def _is_valid_small_bbox(bbox: Any) -> bool:
    """仅渲染紧凑局部小框；空值或面积超过 62% 的整屏大框一律抑制。"""
    if not isinstance(bbox, list) or len(bbox) != 4:
        return False
    try:
        x1, y1, x2, y2 = [max(0.0, min(1.0, float(v))) for v in bbox]
    except (TypeError, ValueError):
        return False
    if x1 > x2:
        x1, x2 = x2, x1
    if y1 > y2:
        y1, y2 = y2, y1
    area = (x2 - x1) * (y2 - y1)
    return 0.0004 <= area <= MAX_OVERLAY_AREA


def _active_data(note: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    frames = list(note.get("frames") or [])
    kept_idx = {i for i, f in enumerate(frames) if f.get("enabled", True) is not False}
    pts = [
        p
        for p in (note.get("attentionPoints") or [])
        if p.get("enabled", True) is not False and int(p.get("frameIndex", 0)) in kept_idx
    ]
    return frames, pts


def _chronological_points(pts: List[Dict[str, Any]], frames: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    def _sort_key(p: Dict[str, Any]) -> Tuple[int, float, int]:
        fidx = int(p.get("frameIndex", 0))
        ts_raw = p.get("timestamp")
        if not ts_raw and 0 <= fidx < len(frames):
            ts_raw = frames[fidx].get("timestampLabel") or frames[fidx].get("timestamp")
        return (fidx, _timestamp_to_sec(str(ts_raw or "00:00")), int(p.get("id", 0)))

    return sorted(pts, key=_sort_key)


def _extract_point_view(p: Dict[str, Any], frame: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    ts = str(p.get("timestamp") or (frame.get("timestampLabel") if frame else "") or "").strip()
    stage = str(p.get("stage") or (frame.get("stage") if frame else "") or "practice").strip().lower()
    if stage not in STAGE_BADGE_LABELS:
        stage = "practice"
    kind = str(p.get("kind") or "step").strip().lower()
    color = STAGE_COLORS.get(stage, KIND_COLORS.get(kind, "#2563eb"))

    frame_summary = str(p.get("frameSummary") or p.get("boardText") or p.get("summary") or "").strip()
    frame_takeaway = str(p.get("frameTakeaway") or "").strip()
    raw_kps = p.get("keyPoints")
    key_points: List[str] = []
    if isinstance(raw_kps, list) and raw_kps:
        key_points = [_strip_legacy_label(str(k)) for k in raw_kps if _strip_legacy_label(str(k))]
    elif isinstance(raw_kps, str) and raw_kps.strip():
        cleaned = _strip_legacy_label(raw_kps)
        if cleaned:
            key_points = [cleaned]
    else:
        fallback = _strip_legacy_label(str(p.get("drawnMark") or p.get("summary") or ""))
        if fallback:
            key_points = [fallback]

    context_bridge = str(p.get("contextBridge") or p.get("speechNote") or "").strip()
    if context_bridge and any(context_bridge == kp for kp in key_points):
        context_bridge = ""

    mnemonic = _clean_mnemonic(p.get("mnemonic"))
    return {
        "id": int(p.get("id", 0)),
        "title": str(p.get("title") or "关键节点").strip(),
        "timestamp": ts,
        "stage": stage,
        "stageLabel": STAGE_BADGE_LABELS[stage],
        "color": color,
        "frameSummary": frame_summary,
        "frameTakeaway": frame_takeaway,
        "summary": str(p.get("summary") or "").strip(),
        "keyPoints": key_points,
        "contextBridge": context_bridge,
        "mnemonic": mnemonic,
        "bbox": p.get("bbox"),
        "fileName": str(frame.get("fileName") or "") if frame else "",
        "frameIndex": int(p.get("frameIndex", 0)),
    }


def _group_views_by_frame(views: List[Dict[str, Any]], frames: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """按 frameIndex 聚合同帧多点小框标注，确保每张原图只渲染一次并在旁侧配齐说明与小结。"""
    groups: List[Dict[str, Any]] = []
    by_idx: Dict[int, Dict[str, Any]] = {}
    for v in views:
        fidx = v["frameIndex"]
        if fidx not in by_idx:
            fr = frames[fidx] if 0 <= fidx < len(frames) else {}
            g = {
                "frameIndex": fidx,
                "timestamp": v["timestamp"] or str(fr.get("timestampLabel") or "").strip(),
                "stage": v["stage"],
                "stageLabel": v["stageLabel"],
                "color": v["color"],
                "fileName": v["fileName"] or str(fr.get("fileName") or ""),
                "frameTitle": v["title"],
                "frameSummary": v["frameSummary"],
                "miniSummary": v["frameTakeaway"],
                "contextBridge": v["contextBridge"],
                "mnemonics": [],
                "pins": [],
            }
            by_idx[fidx] = g
            groups.append(g)
        g = by_idx[fidx]
        p_num = len(g["pins"]) + 1
        pin = {
            **v,
            "pinIndex": p_num,
            "pinColor": PIN_PALETTE[(p_num - 1) % len(PIN_PALETTE)],
            "hasSmallBox": _is_valid_small_bbox(v.get("bbox")),
        }
        g["pins"].append(pin)
        if not g["frameSummary"] and v["frameSummary"]:
            g["frameSummary"] = v["frameSummary"]
        if not g["miniSummary"] and v["frameTakeaway"]:
            g["miniSummary"] = v["frameTakeaway"]
        if not g["contextBridge"] and v["contextBridge"]:
            g["contextBridge"] = v["contextBridge"]
        if v["mnemonic"] and v["mnemonic"] not in g["mnemonics"]:
            g["mnemonics"].append(v["mnemonic"])

    for g in groups:
        if len(g["pins"]) > 1:
            short_titles = [p["title"] for p in g["pins"][:2]]
            g["frameTitle"] = " / ".join(short_titles) + (f" 等 {len(g['pins'])} 点" if len(g["pins"]) > 2 else "")
            if not g["miniSummary"]:
                bits = [p["summary"] or p["title"] for p in g["pins"][:3] if (p["summary"] or p["title"])]
                g["miniSummary"] = "；".join(bits)
        elif not g["miniSummary"] and g["pins"]:
            p0 = g["pins"][0]
            if p0["summary"] and p0["summary"] != g["frameSummary"]:
                g["miniSummary"] = p0["summary"]
    return groups


def _collect_mnemonics(note: Dict[str, Any], views: List[Dict[str, Any]]) -> List[str]:
    result: List[str] = []
    seen = set()
    for raw in list(note.get("mnemonics") or []) + [v["mnemonic"] for v in views]:
        cleaned = _clean_mnemonic(raw)
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            result.append(cleaned)
    return result


def _get_narrative_flow(note: Dict[str, Any], ordered_pts: List[Dict[str, Any]]) -> List[str]:
    raw = [str(x).strip() for x in (note.get("narrativeFlow") or []) if str(x).strip()]
    return raw if raw else build_narrative_flow(ordered_pts)


def _get_logic_diagram(note: Dict[str, Any], ordered_pts: List[Dict[str, Any]], title: str) -> Dict[str, Any]:
    raw = note.get("logicDiagram")
    if isinstance(raw, dict) and raw.get("nodes"):
        if not raw.get("mermaid"):
            built = build_logic_diagram(ordered_pts, title=title)
            return {**raw, "mermaid": built["mermaid"]}
        return raw
    return build_logic_diagram(ordered_pts, title=title)


def _wrap_svg_lines(text: str, max_chars: int = 24, max_lines: int = 2) -> List[str]:
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    if not s:
        return ["关键节点"]
    lines: List[str] = []
    cur = ""
    cur_w = 0.0
    for ch in s:
        w = 1.0 if ord(ch) > 127 else 0.56
        if cur and cur_w + w > max_chars:
            lines.append(cur)
            if len(lines) >= max_lines:
                lines[-1] = lines[-1][:-1].rstrip() + "…" if len(lines[-1]) > 1 else "…"
                return lines
            cur = ch
            cur_w = w
        else:
            cur += ch
            cur_w += w
    if cur:
        lines.append(cur)
    return lines


def _render_svg_flowchart(diagram: Dict[str, Any]) -> str:
    """生成零外部 CDN、深浅色自适应的内联 SVG 流程图。"""
    nodes = list(diagram.get("nodes") or [])
    edges = list(diagram.get("edges") or [])
    if not nodes:
        return ""

    svg_w = 680
    box_w = 520
    box_x = (svg_w - box_w) // 2
    gap_y = 38
    y_cursor = 24
    layout: Dict[str, Tuple[int, int, int, int]] = {}
    node_elems: List[str] = []

    for idx, node in enumerate(nodes, start=1):
        nid = str(node.get("id") or f"N{idx}")
        st = str(node.get("stage") or "practice").lower()
        accent = STAGE_COLORS.get(st, "#2563eb")
        lines = _wrap_svg_lines(str(node.get("label") or f"节点 {idx}"), max_chars=24, max_lines=2)
        box_h = 44 if len(lines) == 1 else 62
        layout[nid] = (box_x, y_cursor, box_w, box_h)

        text_elems = []
        base_y = y_cursor + (27 if len(lines) == 1 else 25)
        for li, line in enumerate(lines):
            text_elems.append(
                f'<text x="{box_x + 48}" y="{base_y + li * 19}" class="svg-label">{html.escape(line)}</text>'
            )

        node_elems.append(
            f'<g class="svg-node">'
            f'<rect x="{box_x}" y="{y_cursor}" width="{box_w}" height="{box_h}" rx="10" class="svg-box"/>'
            f'<rect x="{box_x}" y="{y_cursor}" width="6" height="{box_h}" rx="3" fill="{accent}"/>'
            f'<circle cx="{box_x + 26}" cy="{y_cursor + box_h // 2}" r="11" fill="{accent}"/>'
            f'<text x="{box_x + 26}" y="{y_cursor + box_h // 2 + 4}" text-anchor="middle" class="svg-num">{idx}</text>'
            f'{"".join(text_elems)}'
            f'</g>'
        )
        y_cursor += box_h + gap_y

    svg_h = max(90, y_cursor - gap_y + 24)
    edge_elems: List[str] = []
    if not edges and len(nodes) >= 2:
        edges = [{"from": nodes[i]["id"], "to": nodes[i + 1]["id"], "label": ""} for i in range(len(nodes) - 1)]

    node_order = {str(n.get("id")): i for i, n in enumerate(nodes)}
    for e in edges:
        src = str(e.get("from") or "")
        dst = str(e.get("to") or "")
        if src not in layout or dst not in layout:
            continue
        sx, sy, sw, sh = layout[src]
        dx, dy, dw, dh = layout[dst]
        elbl = str(e.get("label") or "").strip()
        if node_order.get(dst, 0) == node_order.get(src, 0) + 1:
            x1, y1 = sx + sw // 2, sy + sh
            x2, y2 = dx + dw // 2, dy - 2
            edge_elems.append(
                f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" class="svg-edge" marker-end="url(#vn-arrow)"/>'
            )
            if elbl:
                mid_y = (y1 + y2) // 2 + 4
                edge_elems.append(
                    f'<text x="{x1 + 10}" y="{mid_y}" class="svg-edge-label">{html.escape(elbl[:16])}</text>'
                )
        else:
            side_x = box_x + box_w + 34
            y1 = sy + sh // 2
            y2 = dy + dh // 2
            path_d = f"M {sx + sw} {y1} L {side_x} {y1} L {side_x} {y2} L {dx + dw + 2} {y2}"
            edge_elems.append(
                f'<path d="{path_d}" fill="none" class="svg-edge" stroke-dasharray="4 3" marker-end="url(#vn-arrow)"/>'
            )
            if elbl:
                edge_elems.append(
                    f'<text x="{side_x + 4}" y="{(y1 + y2) // 2}" class="svg-edge-label">{html.escape(elbl[:12])}</text>'
                )

    return (
        f'<svg class="logic-svg" viewBox="0 0 {svg_w} {svg_h}" width="100%" role="img" aria-label="思维逻辑图">'
        f'<defs><marker id="vn-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
        f'<path d="M 0 1 L 10 5 L 0 9 z" fill="#64748b"/></marker></defs>'
        f'{"".join(edge_elems)}{"".join(node_elems)}</svg>'
    )


def _data_uri(images_dir: Path, file_name: str) -> str:
    p = (images_dir / file_name).resolve()
    try:
        p.relative_to(images_dir.resolve())
    except ValueError:
        return ""
    if not p.is_file():
        return ""
    mime = mimetypes.guess_type(str(p))[0] or "image/jpeg"
    return f"data:{mime};base64,{base64.b64encode(p.read_bytes()).decode('ascii')}"


def render_note_markdown(note: Dict[str, Any], related_links: Optional[List[Dict[str, str]]] = None) -> str:
    """生成 Obsidian 兼容的 v1.1 Markdown：一眼抓重点 → 同帧多点标注图文 → 条件口诀 → 行文脉络 → Mermaid 逻辑图。"""
    title = str(note.get("title") or "未命名视界笔记")
    frames, pts = _active_data(note)
    ordered_pts = _chronological_points(pts, frames)
    views = [
        _extract_point_view(p, frames[int(p.get("frameIndex", 0))] if 0 <= int(p.get("frameIndex", 0)) < len(frames) else None)
        for p in ordered_pts
    ]
    groups = _group_views_by_frame(views, frames)
    mnemonics = _collect_mnemonics(note, views)
    narrative = _get_narrative_flow(note, ordered_pts)
    diagram = _get_logic_diagram(note, ordered_pts, title)

    keywords = list(note.get("keywords") or [])
    takeaways = list(note.get("coreTakeaways") or [])
    exec_sum = str(note.get("executiveSummary") or (takeaways[0] if takeaways else "")).strip()
    sav = note.get("tokenSavings") or {}
    saved_pct = sav.get("tokenSavedPercent", note.get("tokenSavedPercent", 0))
    text_saved_pct = sav.get("textSavedPercent", 0)
    vision_mode = str(note.get("visionMode") or "selective")
    pattern = str(note.get("pattern") or "general")
    created_at = str(note.get("createdAt") or "")
    pin_total = sum(1 for v in views if _is_valid_small_bbox(v.get("bbox")))

    tags_yaml = "\n".join(f"  - {k}" for k in ["vision-note", pattern, *keywords[:6]])
    fm_lines = [
        "---",
        f'id: "{note.get("id", "")}"',
        f'title: "{title}"',
        f'pattern: "{pattern}"',
        f'vision_mode: "{vision_mode}"',
        f'source: "{note.get("sourceUrl") or note.get("sourceVideoPath") or note.get("videoName") or ""}"',
        f"created: {created_at[:10]}",
        f"token_saved_percent: {saved_pct}",
    ]
    if float(text_saved_pct or 0) > 0:
        fm_lines.append(f"text_saved_percent: {text_saved_pct}")
    fm_lines.extend(["tags:", tags_yaml, "---", ""])

    metrics = f"共 **{len(groups)}** 张原图 / **{pin_total}** 个小框标注 ｜ 视觉 Token 节省 **`{saved_pct}%`**"
    if float(text_saved_pct or 0) > 0:
        metrics += f" ｜ 字幕清洗压缩 **`{text_saved_pct}%`**"
    metrics += f" ｜ 模式：`{VISION_MODE_LABELS.get(vision_mode, vision_mode)}`"

    lines = fm_lines + [f"# {title}", "", f"> {metrics}", ""]

    if exec_sum or takeaways:
        lines.extend(["## 一眼抓重点", ""])
        if exec_sum:
            lines.extend([f"**一句话主旨**：{exec_sum}", ""])
        for t in takeaways:
            lines.append(f"- {t}")
        lines.append("")

    toc = ["## 目录", ""]
    if exec_sum or takeaways:
        toc.append("- [一眼抓重点](#一眼抓重点)")
    toc.append("- [一、连贯图文精读](#一连贯图文精读)")
    if mnemonics:
        toc.append("- [二、记忆口诀](#二记忆口诀)")
        toc.append("- [三、全片行文脉络](#三全片行文脉络)")
        toc.append("- [四、思维逻辑图](#四思维逻辑图)")
    else:
        toc.append("- [二、全片行文脉络](#二全片行文脉络)")
        toc.append("- [三、思维逻辑图](#三思维逻辑图)")
    if related_links:
        toc.append("- [关联笔记](#关联笔记)")
    lines.extend(toc + [""])

    lines.extend(["## 一、连贯图文精读", ""])
    for f_num, g in enumerate(groups, start=1):
        ts_part = f"`[{g['timestamp']}]` " if g["timestamp"] else ""
        lines.append(f"### {f_num}. {ts_part}{g['frameTitle']}（{g['stageLabel']}）")
        if g["frameSummary"]:
            lines.append(f"**截图内容**：{g['frameSummary']}")
        if g["fileName"]:
            lines.append(f"![{g['timestamp'] or f'帧{f_num}'} 原画面](images/{g['fileName']})")

        if len(g["pins"]) > 1:
            lines.append("**画面要点标注**：")
            for pin in g["pins"]:
                badge = _pin_badge_text(pin["pinIndex"])
                detail = "；".join(pin["keyPoints"]) if pin["keyPoints"] else pin["summary"]
                if detail:
                    lines.append(f"- **{badge} {pin['title']}**：{detail}")
                else:
                    lines.append(f"- **{badge} {pin['title']}**")
            if g["miniSummary"]:
                lines.append(f"**本帧小结**：{g['miniSummary']}")
        elif g["pins"]:
            p0 = g["pins"][0]
            if p0["keyPoints"]:
                lines.append("**关键点**：")
                for kp in p0["keyPoints"]:
                    lines.append(f"- {kp}")
            if g["miniSummary"] and g["miniSummary"] != g["frameSummary"]:
                lines.append(f"**本帧小结**：{g['miniSummary']}")

        if g["contextBridge"]:
            lines.append(f"**衔接说明**：{g['contextBridge']}")
        for m in g["mnemonics"]:
            lines.append(f"> **口诀**：{m}")
        lines.append("")

    if mnemonics:
        lines.extend(["## 二、记忆口诀", ""])
        for m in mnemonics:
            lines.append(f"> {m}")
        lines.append("")
        flow_title, diag_title = "三、全片行文脉络", "四、思维逻辑图"
    else:
        flow_title, diag_title = "二、全片行文脉络", "三、思维逻辑图"

    if narrative:
        lines.extend([f"## {flow_title}", ""])
        for i, step in enumerate(narrative, start=1):
            lines.append(f"{i}. {step}")
        lines.append("")

    mermaid_code = str(diagram.get("mermaid") or "").strip()
    if mermaid_code:
        lines.extend([f"## {diag_title}", "", "```mermaid", mermaid_code, "```", ""])

    if related_links:
        lines.extend(["## 关联笔记", ""])
        for rl in related_links:
            lines.append(f"- [[{rl['title']}]]（共同关键词：{rl.get('shared', '')}）")
        lines.append("")

    if pattern == "trading":
        lines.extend(["> 风险提示：本文仅基于公开视频画面与口述做客观结构化复盘，不构成任何投资或交易建议。", ""])

    return "\n".join(lines).rstrip() + "\n"


def render_note_html(
    note: Dict[str, Any],
    images_dir: Path,
    related_links: Optional[List[Dict[str, str]]] = None,
) -> str:
    """生成零外部 CDN、支持单帧多小框标注 + 旁侧要点说明/小结双向联动的离线 HTML。"""
    title_raw = str(note.get("title") or "未命名视界笔记")
    title = html.escape(title_raw)
    frames, pts = _active_data(note)
    ordered_pts = _chronological_points(pts, frames)
    views = [
        _extract_point_view(p, frames[int(p.get("frameIndex", 0))] if 0 <= int(p.get("frameIndex", 0)) < len(frames) else None)
        for p in ordered_pts
    ]
    groups = _group_views_by_frame(views, frames)
    mnemonics = _collect_mnemonics(note, views)
    narrative = _get_narrative_flow(note, ordered_pts)
    diagram = _get_logic_diagram(note, ordered_pts, title_raw)
    svg_chart = _render_svg_flowchart(diagram)
    mermaid_code = str(diagram.get("mermaid") or "").strip()

    takeaways = list(note.get("coreTakeaways") or [])
    exec_sum = str(note.get("executiveSummary") or (takeaways[0] if takeaways else "")).strip()
    keywords = list(note.get("keywords") or [])
    sav = note.get("tokenSavings") or {}
    saved_pct = sav.get("tokenSavedPercent", note.get("tokenSavedPercent", 0))
    text_saved_pct = sav.get("textSavedPercent", 0)
    vision_mode = str(note.get("visionMode") or "selective")
    vision_label = VISION_MODE_LABELS.get(vision_mode, vision_mode)
    total_pins = sum(1 for g in groups for p in g["pins"] if p["hasSmallBox"])

    uris = {i: _data_uri(images_dir, str(f["fileName"])) for i, f in enumerate(frames) if f.get("fileName")}

    toc: List[str] = []
    if exec_sum or takeaways:
        toc.append('<a href="#sec-tldr" class="toc-link toc-group">一眼抓重点</a>')
    toc.append('<a href="#sec-steps" class="toc-link toc-group">一、连贯图文精读</a>')
    for f_num, g in enumerate(groups, start=1):
        toc.append(
            f'<a href="#step-{f_num}" class="toc-link toc-sub">'
            f'<span class="toc-ts">{html.escape(g["timestamp"])}</span>{f_num}. {html.escape(g["frameTitle"])}</a>'
        )
    if mnemonics:
        toc.append('<a href="#sec-mnem" class="toc-link toc-group">二、记忆口诀</a>')
        flow_h, diag_h = "三、全片行文脉络", "四、思维逻辑图"
    else:
        flow_h, diag_h = "二、全片行文脉络", "三、思维逻辑图"
    if narrative:
        toc.append(f'<a href="#sec-flow" class="toc-link toc-group">{flow_h}</a>')
    if svg_chart or mermaid_code:
        toc.append(f'<a href="#sec-diagram" class="toc-link toc-group">{diag_h}</a>')

    parts: List[str] = []
    if exec_sum or takeaways:
        sum_p = f'<p class="tldr-lead"><strong>一句话主旨：</strong>{html.escape(exec_sum)}</p>' if exec_sum else ""
        lis = "".join(f"<li>{html.escape(t)}</li>" for t in takeaways)
        ul_h = f"<ul>{lis}</ul>" if lis else ""
        parts.append(f'<section id="sec-tldr" class="card tldr-card"><h2>一眼抓重点</h2>{sum_p}{ul_h}</section>')

    frame_cards: List[str] = []
    for f_num, g in enumerate(groups, start=1):
        uri = uris.get(g["frameIndex"], "")
        stage_color = g["color"]
        pin_overlays: List[str] = []
        callout_items: List[str] = []
        is_multi = len(g["pins"]) > 1

        for pin in g["pins"]:
            pin_key = f"{f_num}-{pin['pinIndex']}"
            pcolor = pin["pinColor"]
            if pin["hasSmallBox"]:
                x1, y1, x2, y2 = [max(0.0, min(1.0, float(val))) for val in pin["bbox"]]
                pin_overlays.append(
                    f'<div class="pin" data-pin="{pin_key}" '
                    f'style="left:{x1*100:.2f}%;top:{y1*100:.2f}%;'
                    f'width:{max(0.02, x2-x1)*100:.2f}%;height:{max(0.02, y2-y1)*100:.2f}%;'
                    f'--pin-color:{pcolor};border-color:{pcolor};background:{pcolor}14;">'
                    f'<span class="dot" style="background:{pcolor}">{pin["pinIndex"]}</span></div>'
                )

            kp_html = ""
            if pin["keyPoints"]:
                kp_lis = "".join(f"<li>{html.escape(kp)}</li>" for kp in pin["keyPoints"])
                kp_html = f"<ul>{kp_lis}</ul>"
            elif pin["summary"]:
                kp_html = f'<p class="callout-desc">{html.escape(pin["summary"])}</p>'

            badge_num = f'<span class="c-num" style="background:{pcolor}">{pin["pinIndex"]}</span>' if (is_multi or pin["hasSmallBox"]) else ""
            item_title = html.escape(pin["title"])
            if is_multi or pin["hasSmallBox"]:
                callout_items.append(
                    f'<div class="callout-item" data-pin="{pin_key}" style="--pin-color:{pcolor}">'
                    f'<div class="callout-head">{badge_num}<strong>{item_title}</strong></div>'
                    f'{kp_html}</div>'
                )
            else:
                callout_items.append(
                    f'<div class="kp-box"><strong>关键点</strong>{kp_html}</div>'
                )

        shot_html = ""
        if uri:
            shot_html = (
                f'<div class="frame-media"><div class="shot">'
                f'<img src="{uri}" alt="{html.escape(g["frameTitle"])}"/>'
                f'{"".join(pin_overlays)}</div></div>'
            )

        fs_html = f'<p class="frame-sum"><strong>截图内容：</strong>{html.escape(g["frameSummary"])}</p>' if g["frameSummary"] else ""
        mini_html = f'<div class="mini-sum"><strong>本帧小结：</strong>{html.escape(g["miniSummary"])}</div>' if g["miniSummary"] else ""
        bridge_html = f'<p class="bridge"><strong>衔接说明：</strong>{html.escape(g["contextBridge"])}</p>' if g["contextBridge"] else ""
        mnem_html = "".join(f'<div class="mnem-pill"><strong>口诀：</strong>{html.escape(m)}</div>' for m in g["mnemonics"])

        pin_count_badge = (
            f'<span class="pin-chip">{sum(1 for p in g["pins"] if p["hasSmallBox"])} 处小框</span>'
            if any(p["hasSmallBox"] for p in g["pins"])
            else '<span class="pin-chip muted">参考帧</span>'
        )
        grid_cls = "frame-grid" if shot_html else "frame-grid single-col"
        frame_cards.append(
            f'<article id="step-{f_num}" class="card frame-card">'
            f'<div class="head">'
            f'<span class="step-num" style="background:{stage_color}">{f_num}</span>'
            f'<h3>{html.escape(g["frameTitle"])}</h3>'
            f'<span class="badge" style="background:{stage_color}18;color:{stage_color};border:1px solid {stage_color}44">{html.escape(g["stageLabel"])}</span>'
            f'{pin_count_badge}'
            + (f'<span class="ts">{html.escape(g["timestamp"])}</span>' if g["timestamp"] else "")
            + f'</div><div class="{grid_cls}">{shot_html}'
            f'<div class="frame-panel">{fs_html}<div class="callout-list">{"".join(callout_items)}</div>{mini_html}{bridge_html}{mnem_html}</div>'
            f'</div></article>'
        )
    parts.append(f'<section id="sec-steps"><h2>一、连贯图文精读</h2><div class="timeline">{"".join(frame_cards)}</div></section>')

    if mnemonics:
        mn_items = "".join(f"<blockquote>{html.escape(m)}</blockquote>" for m in mnemonics)
        parts.append(f'<section id="sec-mnem" class="card mnem-section"><h2>二、记忆口诀</h2>{mn_items}</section>')

    if narrative:
        flow_lis = "".join(f"<li>{html.escape(s)}</li>" for s in narrative)
        parts.append(f'<section id="sec-flow" class="card"><h2>{flow_h}</h2><ol class="flow-list">{flow_lis}</ol></section>')

    if svg_chart or mermaid_code:
        mm_details = ""
        if mermaid_code:
            mm_details = (
                f'<details class="mm-details"><summary>查看 / 复制 Mermaid 源码</summary>'
                f'<div class="mm-bar"><button class="btn" id="copy-mm" type="button">复制源码</button></div>'
                f'<pre id="mm-src"><code>{html.escape(mermaid_code)}</code></pre></details>'
            )
        parts.append(f'<section id="sec-diagram" class="card"><h2>{diag_h}</h2><div class="svg-wrap">{svg_chart}</div>{mm_details}</section>')

    if related_links:
        rel = "".join(f'<li>[[{html.escape(r["title"])}]]（{html.escape(r.get("shared", ""))}）</li>' for r in related_links)
        parts.append(f'<section class="card"><h2>关联笔记</h2><ul>{rel}</ul></section>')

    if str(note.get("pattern") or "") == "trading":
        parts.append('<p class="disclaimer">风险提示：本文仅基于公开视频画面与口述做客观结构化复盘，不构成任何投资或交易建议。</p>')

    meta_text = f"{len(groups)} 张原图 · {total_pins} 个小框标注 · 视觉 Token 省 {saved_pct}%"
    if float(text_saved_pct or 0) > 0:
        meta_text += f" · 字幕清洗压缩 {text_saved_pct}%"
    meta_text += f" · {vision_label}"
    kw_html = "".join(f'<span class="kw">{html.escape(k)}</span>' for k in keywords[:10])

    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8"/><meta name="viewport" content="width=device-width,initial-scale=1.0"/>
<title>{title} — 视界笔记</title>
<style>
*{{box-sizing:border-box}}
:root{{--bg:#f4f6fb;--surface:#fff;--text:#1e293b;--muted:#64748b;--border:#e2e8f0;--accent:#2563eb;--soft:#eff6ff;--kp-bg:#f0fdf4;--kp-border:#86efac;--sum-bg:#f8fafc;--mn-bg:#f5f3ff;--mn-border:#c4b5fd}}
body{{margin:0;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;background:var(--bg);color:var(--text);line-height:1.6}}
.layout{{display:grid;grid-template-columns:268px 1fr;min-height:100vh}}
.sidebar{{position:sticky;top:0;height:100vh;overflow-y:auto;background:var(--surface);border-right:1px solid var(--border);padding:18px 14px}}
.brand{{font-weight:700;color:var(--accent);font-size:15px;margin-bottom:10px}}
.controls{{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:12px}}
.btn{{border:1px solid var(--border);background:var(--surface);color:var(--text);border-radius:6px;padding:4px 9px;font-size:12px;cursor:pointer}}
.btn:hover{{border-color:var(--accent);color:var(--accent)}}
.toc-link{{display:block;text-decoration:none;color:var(--muted);padding:5px 8px;border-radius:6px;font-size:13px;margin-bottom:2px}}
.toc-link:hover{{background:var(--soft);color:var(--accent)}}
.toc-group{{font-weight:600;color:var(--text);margin-top:10px}}
.toc-sub{{padding-left:14px;font-size:12px}}
.toc-ts{{font-family:monospace;color:var(--accent);margin-right:6px}}
.main{{max-width:1180px;width:100%;margin:0 auto;padding:24px 20px 64px}}
.hero,.card{{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:18px 20px;margin-bottom:16px}}
.hero h1{{margin:0 0 8px;font-size:22px}}
.meta{{font-size:13px;color:var(--muted);margin-bottom:10px}}
.kw{{display:inline-block;background:var(--soft);color:var(--accent);border:1px solid #bfdbfe;border-radius:999px;padding:2px 9px;font-size:12px;margin:0 6px 6px 0}}
.tldr-card{{border-left:4px solid var(--accent)}}
.tldr-lead{{margin:6px 0 10px;font-size:14px}}
section>h2,.card>h2{{font-size:18px;margin:0 0 12px}}
section>h2{{border-left:4px solid var(--accent);padding-left:10px;margin-top:20px}}
.timeline{{display:flex;flex-direction:column;gap:16px}}
.frame-card{{margin-bottom:0}}
.head{{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin-bottom:12px}}
.head h3{{margin:0;font-size:16px}}
.step-num{{width:24px;height:24px;border-radius:999px;color:#fff;font-size:12px;font-weight:700;display:inline-flex;align-items:center;justify-content:center}}
.badge{{font-size:12px;padding:1px 8px;border-radius:999px;font-weight:600}}
.pin-chip{{font-size:12px;padding:1px 8px;border-radius:999px;background:var(--soft);color:var(--accent);border:1px solid #bfdbfe}}
.pin-chip.muted{{background:var(--bg);color:var(--muted);border-color:var(--border)}}
.ts{{font-family:monospace;font-size:12px;background:var(--bg);padding:2px 7px;border-radius:4px;margin-left:auto}}
.frame-grid{{display:grid;grid-template-columns:minmax(0,1.45fr) minmax(280px,1fr);gap:16px;align-items:start}}
.frame-grid.single-col{{grid-template-columns:1fr}}
.shot{{position:relative;border-radius:8px;overflow:hidden;border:1px solid var(--border);background:#0f172a}}
.shot img{{width:100%;display:block}}
.pin{{position:absolute;border:2px solid var(--pin-color,var(--accent));border-radius:5px;cursor:pointer;transition:opacity .15s,box-shadow .15s,border-width .15s,background-color .15s}}
.pin.active{{border-width:3px;box-shadow:0 0 0 3px #ffffffcc,0 0 12px rgba(15,23,42,.45);z-index:5}}
.hide-pins .pin{{opacity:0;pointer-events:none}}
.dot{{position:absolute;top:-10px;left:-10px;width:20px;height:20px;border-radius:999px;color:#fff;font-size:12px;font-weight:700;display:flex;align-items:center;justify-content:center;border:2px solid #fff;box-shadow:0 1px 4px rgba(0,0,0,.35)}}
.frame-panel{{display:flex;flex-direction:column;gap:10px}}
.frame-sum{{margin:0;font-size:13px;color:var(--muted)}}
.callout-list{{display:flex;flex-direction:column;gap:8px}}
.callout-item{{border:1px solid var(--border);border-left:4px solid var(--pin-color,var(--accent));border-radius:8px;padding:9px 11px;background:var(--surface);font-size:13px;cursor:pointer;transition:border-color .15s,background-color .15s,box-shadow .15s}}
.callout-item.active,.callout-item:hover{{background:var(--soft);box-shadow:0 0 0 1px var(--pin-color,var(--accent))}}
.callout-head{{display:flex;align-items:center;gap:7px;margin-bottom:4px}}
.callout-head strong{{font-size:13px}}
.c-num{{width:20px;height:20px;flex:0 0 20px;border-radius:999px;color:#fff;font-size:12px;font-weight:700;display:inline-flex;align-items:center;justify-content:center}}
.callout-item ul,.kp-box ul{{margin:4px 0 0;padding-left:18px}}
.callout-item li,.kp-box li{{margin-bottom:2px}}
.callout-desc{{margin:4px 0 0}}
.kp-box{{background:var(--kp-bg);border:1px solid var(--kp-border);border-radius:8px;padding:10px 12px;font-size:13px}}
.mini-sum{{background:var(--sum-bg);border-left:3px solid var(--accent);border-radius:6px;padding:8px 11px;font-size:13px}}
.bridge{{margin:0;font-size:12px;color:var(--muted)}}
.mnem-pill,.mnem-section blockquote{{background:var(--mn-bg);border-left:4px solid #7c3aed;border-radius:6px;padding:8px 12px;margin:0;font-size:13px}}
.compact-mode .bridge,.compact-mode .frame-sum{{display:none}}
.flow-list{{margin:0;padding-left:20px;display:flex;flex-direction:column;gap:6px;font-size:14px}}
.svg-wrap{{overflow-x:auto;padding:4px 0}}
.svg-box{{fill:var(--surface);stroke:var(--border);stroke-width:1.4}}
.svg-label{{fill:var(--text);font-size:13px;font-weight:500}}
.svg-num{{fill:#fff;font-size:12px;font-weight:700}}
.svg-edge{{stroke:#64748b;stroke-width:1.6}}
.svg-edge-label{{fill:var(--muted);font-size:12px}}
.mm-details{{margin-top:12px;border-top:1px dashed var(--border);padding-top:10px}}
.mm-details summary{{cursor:pointer;font-size:13px;color:var(--accent);font-weight:500}}
.mm-bar{{margin:8px 0 4px}}
pre{{background:var(--bg);border:1px solid var(--border);border-radius:8px;padding:12px;overflow-x:auto;font-size:12px;margin:0}}
.disclaimer{{font-size:12px;color:var(--muted);text-align:center;margin-top:20px}}
@media(max-width:960px){{.frame-grid{{grid-template-columns:1fr}}}}
@media(max-width:860px){{.layout{{grid-template-columns:1fr}}.sidebar{{position:static;height:auto;border-right:none;border-bottom:1px solid var(--border)}}}}
@media(prefers-color-scheme:dark){{:root{{--bg:#0f172a;--surface:#1e293b;--text:#e2e8f0;--muted:#94a3b8;--border:#334155;--accent:#60a5fa;--soft:#172554;--kp-bg:#052e16;--kp-border:#166534;--sum-bg:#0f172a;--mn-bg:#2e1065;--mn-border:#6d28d9}}.kw,.pin-chip{{border-color:#1d4ed8}}}}
@media print{{.sidebar,.controls,.mm-details{{display:none}}.layout{{display:block}}.main{{max-width:100%;padding:0}}.frame-card{{break-inside:avoid}}}}
</style></head><body><div class="layout">
<nav class="sidebar">
<div class="brand">视界笔记 v1.1</div>
<div class="controls">
<button class="btn" id="tog-pins" type="button">隐藏标注</button>
<button class="btn" id="tog-compact" type="button">仅看重点</button>
</div>{"".join(toc)}</nav>
<main class="main">
<header class="hero"><h1>{title}</h1><div class="meta">{html.escape(meta_text)}</div><div>{kw_html}</div></header>
{"".join(parts)}</main></div>
<script>
const bp=document.getElementById('tog-pins');bp.onclick=()=>{{const h=document.body.classList.toggle('hide-pins');bp.textContent=h?'显示标注':'隐藏标注';}};
const bc=document.getElementById('tog-compact');bc.onclick=()=>{{const c=document.body.classList.toggle('compact-mode');bc.textContent=c?'完整展开':'仅看重点';}};
const setActive=(key,on)=>{{document.querySelectorAll(`[data-pin="${{key}}"]`).forEach(el=>el.classList.toggle('active',on));}};
document.querySelectorAll('[data-pin]').forEach(el=>{{
  const key=el.dataset.pin;
  el.addEventListener('mouseenter',()=>setActive(key,true));
  el.addEventListener('mouseleave',()=>setActive(key,false));
  el.addEventListener('click',()=>{{
    const willOn=!el.classList.contains('active');
    document.querySelectorAll('[data-pin].active').forEach(x=>x.classList.remove('active'));
    if(willOn)setActive(key,true);
  }});
}});
const cm=document.getElementById('copy-mm');if(cm){{cm.onclick=async()=>{{const txt=document.getElementById('mm-src').innerText;try{{await navigator.clipboard.writeText(txt);cm.textContent='已复制';setTimeout(()=>cm.textContent='复制源码',1600);}}catch(e){{cm.textContent='请手动复制';}}}};}}
</script></body></html>"""


def render_batch_synthesis(notes: List[Dict[str, Any]], batch_title: str = "") -> Tuple[str, str]:
    """生成多视频跨篇统一规律与方法论总文档（含 Mermaid 与零 CDN 离线 SVG 总览图）。"""
    title = batch_title.strip() or f"视界笔记 · 跨视频规律总文档（{len(notes)} 篇）"
    kw_counter: Counter = Counter()
    for n in notes:
        for k in (n.get("keywords") or []):
            kw_counter[k] += 1
    shared_kws = [k for k, c in kw_counter.most_common(12) if c >= 2] or [k for k, _ in kw_counter.most_common(8)]

    syn_nodes: List[Dict[str, str]] = [{"id": "ROOT", "label": _sanitize_mermaid_label(title, 26), "stage": "concept"}]
    syn_edges: List[Dict[str, str]] = []
    mm_lines = ["flowchart TD", f'    ROOT["{_sanitize_mermaid_label(title, 26)}"]']

    md_lines = [
        "---",
        f'title: "{title}"',
        f"note_count: {len(notes)}",
        "tags: [vision-note, synthesis]",
        "---",
        "",
        f"# {title}",
        "",
        "## 一、视频对比总表",
        "",
        "| # | 标题 / 双链 | 模式 | 概念/推演/总结 | 省 Token | 笔记路径 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    rows_html = []
    sop_html = []

    for i, n in enumerate(notes, start=1):
        arc = n.get("arcCounts") or {}
        arc_s = f"{arc.get('concept', 0)}/{arc.get('practice', 0)}/{arc.get('summary', 0)}"
        sav = (n.get("tokenSavings") or {}).get("tokenSavedPercent", n.get("tokenSavedPercent", 0))
        note_md = n.get("noteMarkdownPath") or ""
        nt = str(n.get("title") or f"视频 {i}")
        md_lines.append(f"| {i} | [[{nt}]] | `{n.get('pattern', 'general')}` | {arc_s} | {sav}% | `{note_md}` |")
        rows_html.append(
            f"<tr><td>{i}</td><td><strong>{html.escape(nt)}</strong></td>"
            f"<td><code>{html.escape(str(n.get('pattern', 'general')))}</code></td>"
            f"<td>{arc_s}</td><td>{sav}%</td></tr>"
        )
        nid = f"V{i}"
        lbl = _sanitize_mermaid_label(nt, 24)
        syn_nodes.append({"id": nid, "label": lbl, "stage": "practice"})
        syn_edges.append({"from": "ROOT", "to": nid, "label": ""})
        mm_lines.append(f'    {nid}["{lbl}"]')
        mm_lines.append(f"    ROOT --> {nid}")

    syn_nodes.append({"id": "SYN", "label": "提炼共性规律与行动清单", "stage": "summary"})
    mm_lines.append('    SYN["提炼共性规律与行动清单"]')
    for i in range(1, len(notes) + 1):
        syn_edges.append({"from": f"V{i}", "to": "SYN", "label": ""})
        mm_lines.append(f"    V{i} --> SYN")
    syn_diagram = {"nodes": syn_nodes, "edges": syn_edges, "mermaid": "\n".join(mm_lines)}

    md_lines.extend(["", "## 二、共性关键词与知识脉络", ""])
    md_lines.append(" / ".join(f"`{k}`" for k in shared_kws) or "暂无重叠关键词")
    md_lines.extend(["", "## 三、统一规律与方法论（分篇要点汇编）", ""])

    for n in notes:
        t_list = list(n.get("coreTakeaways") or [])
        md_lines.append(f"### [[{n.get('title', '')}]]")
        li = []
        for t in t_list[:4]:
            md_lines.append(f"- {t}")
            li.append(f"<li>{html.escape(t)}</li>")
        md_lines.append("")
        sop_html.append(
            f'<div class="card"><h3>{html.escape(str(n.get("title", "")))}</h3><ul>{"".join(li) or "<li>待补充精读要点</li>"}</ul></div>'
        )

    md_lines.extend([
        "## 四、跨视频结构总览图",
        "",
        "```mermaid",
        syn_diagram["mermaid"],
        "```",
        "",
        "## 五、高频易错点与适用边界",
        "",
        "- 音画信号冲突时优先信任音频逻辑锚点；关键数值与代码字符以真实原图为准。",
        "- 涉及交易/高风险决策内容时，上述复盘仅做客观规律记录，不构成投资建议。",
        "",
    ])
    md = "\n".join(md_lines)

    kw_pills = "".join(f'<span class="kw">{html.escape(k)}</span>' for k in shared_kws)
    svg_overview = _render_svg_flowchart(syn_diagram)
    html_doc = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8"/><meta name="viewport" content="width=device-width,initial-scale=1.0"/>
<title>{html.escape(title)}</title>
<style>
*{{box-sizing:border-box}}
:root{{--bg:#f4f6fb;--surface:#fff;--text:#1e293b;--muted:#64748b;--border:#e2e8f0;--accent:#2563eb;--soft:#eff6ff}}
body{{margin:0;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;background:var(--bg);color:var(--text);line-height:1.65}}
.layout{{display:grid;grid-template-columns:250px 1fr;min-height:100vh}}
.sidebar{{position:sticky;top:0;height:100vh;background:var(--surface);border-right:1px solid var(--border);padding:18px 14px}}
.sidebar a{{display:block;color:var(--muted);text-decoration:none;padding:6px 8px;border-radius:6px;font-size:13px}}
.sidebar a:hover{{background:var(--soft);color:var(--accent)}}
.main{{max-width:960px;width:100%;margin:0 auto;padding:24px}}
.card{{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:18px;margin-bottom:16px}}
table{{width:100%;border-collapse:collapse;font-size:13px}}th,td{{border:1px solid var(--border);padding:8px;text-align:left}}th{{background:var(--bg)}}
.kw{{display:inline-block;background:var(--soft);color:var(--accent);border:1px solid #bfdbfe;border-radius:999px;padding:2px 9px;font-size:12px;margin:0 6px 6px 0}}
.svg-box{{fill:var(--surface);stroke:var(--border);stroke-width:1.4}}.svg-label{{fill:var(--text);font-size:13px;font-weight:500}}.svg-num{{fill:#fff;font-size:12px;font-weight:700}}.svg-edge{{stroke:#64748b;stroke-width:1.6}}.svg-edge-label{{fill:var(--muted);font-size:12px}}
@media(max-width:860px){{.layout{{grid-template-columns:1fr}}.sidebar{{position:static;height:auto}}}}
@media(prefers-color-scheme:dark){{:root{{--bg:#0f172a;--surface:#1e293b;--text:#e2e8f0;--muted:#94a3b8;--border:#334155;--accent:#60a5fa;--soft:#172554}}}}
</style></head><body><div class="layout">
<nav class="sidebar"><strong style="color:var(--accent);display:block;margin-bottom:12px;">总文档目录</strong>
<a href="#cmp">一、视频对比总表</a><a href="#kws">二、共性关键词</a><a href="#sop">三、分篇规律汇编</a><a href="#map">四、结构总览图</a></nav>
<main class="main"><h1>{html.escape(title)}</h1>
<section id="cmp" class="card"><h2>一、视频对比总表</h2><table><thead><tr><th>#</th><th>标题</th><th>模式</th><th>概念/推演/总结</th><th>省 Token</th></tr></thead><tbody>{"".join(rows_html)}</tbody></table></section>
<section id="kws" class="card"><h2>二、共性关键词</h2><div>{kw_pills}</div></section>
<section id="sop"><h2>三、分篇规律汇编</h2>{"".join(sop_html)}</section>
<section id="map" class="card"><h2>四、跨视频结构总览图</h2>{svg_overview}</section></main></div></body></html>"""
    return md, html_doc
