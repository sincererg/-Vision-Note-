"""视界笔记主归档流水线：单视频归档 + 多视频批量 fault-isolated 归档 + 自动跨篇总结。"""

import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from .asr import (
    clean_transcript_segments,
    detect_asr_engines,
    format_timestamp,
    parse_subtitles,
    transcribe_video,
)
from .attention import (
    ESTIMATED_TOKENS_PER_FRAME,
    capture_original_frames,
    cross_validate_multimodal,
    refine_annotations,
    select_vision_inspect_indices,
)
from .ingest import download_video_url, expand_targets, find_companion_subtitle
from .patterns import auto_detect_pattern
from .providers import analyze_frames_with_provider, resolve_vision_mode
from .vault import VisionNoteVault


def archive_single(
    vault: VisionNoteVault,
    target_kind: str,
    target_value: str,
    pattern: str = "auto",
    srt_path: Optional[str] = None,
    transcript_text: str = "",
    max_frames: int = 8,
    min_gap_sec: int = 10,
    custom_keywords: Optional[List[str]] = None,
    use_asr: bool = False,
    note_id: Optional[str] = None,
    vision_mode: Optional[str] = None,
    max_vision_frames: Optional[int] = None,
) -> Dict[str, Any]:
    """归档单个视频（本地路径或公开 URL），返回完整落盘元数据。"""
    source_url = ""
    managed = False
    if target_kind == "url":
        source_url = target_value
        video_file, dl_srt = download_video_url(target_value, vault.sources_dir)
        managed = True
        if not srt_path and dl_srt:
            srt_path = str(dl_srt)
    else:
        video_file = Path(target_value).expanduser().resolve()
        if not video_file.is_file():
            raise FileNotFoundError(f"找不到本地视频：{video_file}")
        if not srt_path:
            comp = find_companion_subtitle(video_file)
            if comp:
                srt_path = str(comp)
        managed = str(video_file).startswith(str(vault.sources_dir.resolve()))

    # 字幕优先 -> ASR 兜底
    segments: List[Dict[str, Any]] = []
    transcript_source = "none"
    if transcript_text.strip():
        segments = parse_subtitles(transcript_text)
        transcript_source = "provided_text" if segments else "none"
    if not segments and srt_path and Path(srt_path).is_file():
        segments = parse_subtitles(Path(srt_path).read_text(encoding="utf-8", errors="ignore"))
        transcript_source = "subtitle_file" if segments else "none"
    if not segments and use_asr:
        caps = detect_asr_engines()
        if caps["fasterWhisper"] or caps["openaiWhisper"] or caps["openaiApi"]:
            asr_res = transcribe_video(video_file, engine="auto")
            segments = asr_res["segments"]
            transcript_source = asr_res["engine"]
    if not segments:
        transcript_source = "prosody_fallback"

    # 本地去水分清洗：合并滚动重复字幕、剔除口语停顿词
    segments, text_savings = clean_transcript_segments(segments)
    full_transcript = "\n".join(f"[{format_timestamp(s['start'])}] {s['text']}" for s in segments) if segments else ""
    chosen_pattern = auto_detect_pattern(video_file.stem, full_transcript) if (not pattern or pattern == "auto") else pattern
    eff_vision_mode, eff_max_vision = resolve_vision_mode(vision_mode, max_vision_frames)

    # Stage 1 & 2: 零 Token 视听交叉验证（冲突优先信音频）
    cv = cross_validate_multimodal(
        video_path=video_file,
        segments=segments,
        max_frames=max(1, max_frames),
        min_gap_sec=max(2, min_gap_sec),
        custom_keywords=custom_keywords,
    )

    # Stage 3: 截取高清真实原图 JPG 到 vault/notes/.../images/
    nid = note_id or f"vn_{uuid.uuid4().hex[:10]}"
    note_dir = vault.allocate_note_dir(video_file.stem, nid)
    frames = capture_original_frames(
        ffmpeg_exe=cv["ffmpegExe"],
        video_path=video_file,
        selected_slots=cv["selectedSlots"],
        images_dir=note_dir / "images",
    )
    inspected_indices = select_vision_inspect_indices(
        frames,
        vision_mode=eff_vision_mode,
        max_vision_frames=eff_max_vision,
    )

    token_savings = dict(cv["tokenSavings"])
    baseline_frames = max(1, int(token_savings.get("baselineFrames1Fps") or 1))
    inspected_cnt = len(inspected_indices)
    token_savings.update(
        {
            "visionMode": eff_vision_mode,
            "inspectedFrames": inspected_cnt,
            "effectiveVisualTokens": inspected_cnt * ESTIMATED_TOKENS_PER_FRAME,
            "effectiveTokenSavedPercent": round(((baseline_frames - inspected_cnt) / baseline_frames) * 100.0, 2),
            "textSavedPercent": text_savings["textSavedPercent"],
            "rawTranscriptChars": text_savings["rawChars"],
            "cleanedTranscriptChars": text_savings["cleanedChars"],
        }
    )

    # 模型标注或宿主智能体零 Key 接管
    prov_res = analyze_frames_with_provider(
        frames=frames,
        transcript=full_transcript,
        pattern_name=chosen_pattern,
        vision_mode=eff_vision_mode,
        max_vision_frames=eff_max_vision,
    )

    # Stage 4: 回对照全文校准并生成连贯 1→N 脉络与逻辑图
    refined = refine_annotations(
        raw_points=prov_res.get("attentionPoints") or [],
        frames=frames,
        segments=segments,
        arc=cv["arc"],
        custom_keywords=custom_keywords,
        title=video_file.stem,
    )

    exec_summary = str(prov_res.get("executiveSummary") or refined["executiveSummary"]).strip()
    core_takeaways = prov_res.get("coreTakeaways") or refined["coreTakeaways"]
    narrative_flow = prov_res.get("narrativeFlow") or refined["narrativeFlow"]
    mnemonics = prov_res.get("mnemonics") if prov_res.get("mnemonics") else refined["mnemonics"]
    logic_diagram = prov_res.get("logicDiagram") or refined["logicDiagram"]

    saved = vault.save_note(
        {
            "id": nid,
            "title": video_file.stem,
            "videoName": video_file.name,
            "pattern": chosen_pattern,
            "visionMode": eff_vision_mode,
            "inspectedFrameCount": inspected_cnt,
            "sourceUrl": source_url,
            "sourceVideoPath": str(video_file),
            "sourceVideoManaged": managed,
            "duration": cv["duration"],
            "mode": prov_res["mode"],
            "provider": prov_res["provider"],
            "model": prov_res["model"],
            "needsAgentInspection": bool(prov_res.get("needsAgentInspection", False)),
            "transcriptSource": transcript_source,
            "transcript": full_transcript,
            "textSavings": text_savings,
            "frames": frames,
            "attentionPoints": refined["attentionPoints"],
            "keywords": refined["keywords"],
            "arcCounts": refined["arcCounts"],
            "executiveSummary": exec_summary,
            "coreTakeaways": core_takeaways,
            "narrativeFlow": narrative_flow,
            "mnemonics": mnemonics,
            "logicDiagram": logic_diagram,
            "prunedVisualNoise": cv["prunedVisualNoise"],
            "junkSegments": cv["junkSegments"],
            "tokenSavings": token_savings,
        },
        note_dir=note_dir,
    )
    return saved


def archive_batch(
    vault: VisionNoteVault,
    raw_targets: List[str],
    pattern: str = "auto",
    srt_map: Optional[Dict[str, str]] = None,
    max_frames: int = 8,
    min_gap_sec: int = 10,
    custom_keywords: Optional[List[str]] = None,
    use_asr: bool = False,
    batch_title: str = "",
    vision_mode: Optional[str] = None,
    max_vision_frames: Optional[int] = None,
) -> Dict[str, Any]:
    """批量归档 1–N 个混合视频/文件夹/链接（单条失败绝不中断整批），≥2 篇自动生成跨篇总文档。"""
    expanded = expand_targets(raw_targets)
    succeeded: List[Dict[str, Any]] = []
    failed: List[Dict[str, str]] = []

    for item in expanded:
        t_val = item["target"]
        srt_p = (srt_map or {}).get(t_val)
        try:
            saved = archive_single(
                vault=vault,
                target_kind=item["kind"],
                target_value=t_val,
                pattern=pattern,
                srt_path=srt_p,
                max_frames=max_frames,
                min_gap_sec=min_gap_sec,
                custom_keywords=custom_keywords,
                use_asr=use_asr,
                vision_mode=vision_mode,
                max_vision_frames=max_vision_frames,
            )
            succeeded.append(saved)
        except Exception as err:
            failed.append({"target": t_val, "kind": item["kind"], "error": str(err)[:400]})

    synthesis = None
    if len(succeeded) >= 2:
        synthesis = vault.save_batch_synthesis(succeeded, batch_title=batch_title)

    return {
        "totalTargets": len(expanded),
        "succeededCount": len(succeeded),
        "failedCount": len(failed),
        "notes": [
            {
                "id": n["id"],
                "title": n["title"],
                "pattern": n["pattern"],
                "mode": n["mode"],
                "visionMode": n.get("visionMode", "selective"),
                "inspectedFrameCount": n.get("inspectedFrameCount", 0),
                "needsAgentInspection": n.get("needsAgentInspection", False),
                "frameCount": len(n.get("frames") or []),
                "tokenSavedPercent": n["tokenSavedPercent"],
                "noteMarkdownPath": n["noteMarkdownPath"],
                "noteHtmlPath": n["noteHtmlPath"],
                "imagesDir": n["imagesDir"],
                "sourceVideoRetained": n["sourceVideoRetained"],
                "sourceVideoSizeBytes": n["sourceVideoSizeBytes"],
            }
            for n in succeeded
        ],
        "failed": failed,
        "synthesis": synthesis,
        "cleanupPrompt": "文档已全部归档。看完后满意请调用 vision_note_cleanup_source 一键删除原视频释放空间（高清原图与文档全部保留）；不满意可继续编辑或重新解析。",
    }
