"""视界笔记核心引擎：音频优先四阶段闭环注意力算法（纯 Python 3 标准库 + FFmpeg）。

1. Stage 1 — analyze_transcript_arc     : 通读全文音频/字幕，切分三段知识脉络（concept/practice/summary）与关键词
2. Stage 2 — cross_validate_multimodal  : 0 LLM Token 单遍扫描视觉变化 + 声学语调能量 + 静音垃圾段，冲突优先信任音频
3. Stage 3 — capture_original_frames    : 截取高清真实原画面 JPG（不做二次重绘）
4. Stage 4 — refine_annotations         : 回对照全文校准口述、阶段标签、关键词与核心观点
"""

import math
import re
import statistics
import struct
import subprocess
import tempfile
import wave
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .asr import align_transcript_to_frames, format_timestamp
from .ingest import find_ffmpeg_exe

ESTIMATED_TOKENS_PER_FRAME = 258

STAGE_LABELS = {"concept": "概念公式", "practice": "实战解析", "summary": "规律总结"}

STAGE_CUES: Dict[str, List[str]] = {
    "concept": [
        "定义", "公式", "原理", "概念", "已知", "设函数", "题干", "题目", "背景",
        "结构", "条件", "前提", "思路", "框架", "定义域", "本质", "环境", "版本",
        "definition", "formula", "concept", "problem", "background",
    ],
    "practice": [
        "步骤", "计算", "变形", "展开", "分离", "例题", "解题", "实战", "操作",
        "演示", "下单", "开仓", "平仓", "止盈", "止损", "突破", "背离", "比如",
        "来看", "下一步", "化简", "代入", "平移", "点击", "打开", "输入", "配置",
        "step", "example", "demo", "calculate", "click",
    ],
    "summary": [
        "总结", "规律", "口诀", "结论", "注意", "易错", "核心", "关键", "记住",
        "秒解", "所以", "因此", "一定", "必须", "千万", "复盘", "教训", "通法",
        "归纳", "要点", "重点", "风险", "切记", "避坑", "最后",
        "summary", "remember", "key point", "conclusion", "important", "therefore",
    ],
}

_STOP_WORDS = {
    "这个", "那个", "然后", "就是", "我们", "你们", "他们", "可以", "因为", "所以",
    "如果", "但是", "还是", "这里", "那里", "现在", "一下", "一个", "什么", "怎么",
    "为什么", "大家", "觉得", "看到", "知道", "没有", "不是", "这样", "那样", "非常",
    "比较", "其实", "已经", "开始", "之后", "之前", "或者", "而且", "不过", "可能",
    "需要", "应该", "直接", "出来", "进去", "时候", "东西", "地方", "问题", "今天", "视频",
}


def _probe_duration(video_path: Path, ffprobe_exe: Optional[str]) -> float:
    if not ffprobe_exe:
        return 0.0
    cmd = [
        ffprobe_exe, "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(video_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    try:
        return max(0.0, float((proc.stdout or "").strip()))
    except ValueError:
        return 0.0


def _scan_visual_scene_curve(video_path: Path, ffmpeg_exe: str, sample_fps: float = 0.5) -> Tuple[List[Tuple[float, float]], float]:
    cmd = [
        ffmpeg_exe, "-hide_banner", "-i", str(video_path),
        "-vf", f"fps={sample_fps:.3f},select='gte(scene,0)',metadata=print:file=-",
        "-an", "-f", "null", "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore", check=False)
    combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
    pts_re = re.compile(r"pts_time:([0-9.]+)")
    score_re = re.compile(r"lavfi\.scene_score=([0-9.]+)")
    points: List[Tuple[float, float]] = []
    cur_t: Optional[float] = None
    for line in combined.splitlines():
        mp = pts_re.search(line)
        if mp:
            cur_t = float(mp.group(1))
        ms = score_re.search(line)
        if ms and cur_t is not None:
            points.append((cur_t, float(ms.group(1))))
            cur_t = None
    return points, max((t for t, _ in points), default=0.0)


def _extract_audio_prosody(video_path: Path, ffmpeg_exe: str, duration_sec: int) -> Tuple[List[float], List[bool], List[str]]:
    prosody = [0.0] * duration_sec
    is_silent = [True] * duration_sec
    reasons = [""] * duration_sec
    with tempfile.TemporaryDirectory(prefix="vn_audio_") as tmp_dir:
        wav_path = Path(tmp_dir) / "audio.wav"
        cmd = [
            ffmpeg_exe, "-hide_banner", "-loglevel", "error", "-y", "-i", str(video_path),
            "-vn", "-ac", "1", "-ar", "8000", "-acodec", "pcm_s16le", str(wav_path),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0 or not wav_path.is_file() or wav_path.stat().st_size < 100:
            return prosody, [False] * duration_sec, reasons
        with wave.open(str(wav_path), "rb") as wf:
            sr = wf.getframerate()
            raw = wf.readframes(wf.getnframes())

    sample_count = len(raw) // 2
    if sample_count < sr:
        return prosody, [False] * duration_sec, reasons

    win_len = max(1, sr // 2)
    win_rms: List[float] = []
    win_zcr: List[float] = []
    for off in range(0, sample_count - win_len + 1, win_len):
        samples = struct.unpack_from(f"<{win_len}h", raw, off * 2)
        sq = 0.0
        zc = 0
        prev = samples[0]
        for s in samples:
            sq += s * s
            if (s >= 0 and prev < 0) or (s < 0 and prev >= 0):
                zc += 1
            prev = s
        win_rms.append(math.sqrt(sq / win_len) / 32768.0)
        win_zcr.append(zc / win_len)

    if not win_rms:
        return prosody, [False] * duration_sec, reasons
    mean_rms = statistics.fmean(win_rms)
    std_rms = statistics.pstdev(win_rms) or 1e-6
    mean_zcr = statistics.fmean(win_zcr)
    std_zcr = statistics.pstdev(win_zcr) or 1e-6
    noise_floor = sorted(win_rms)[int(len(win_rms) * 0.15)]
    silence_thr = max(noise_floor * 1.8, mean_rms * 0.25, 0.008)

    silent_streak = 0
    for wi, (rms, zcr) in enumerate(zip(win_rms, win_zcr)):
        sec = min(duration_sec - 1, wi // 2)
        silent_now = rms < silence_thr
        if not silent_now:
            is_silent[sec] = False
        z_rms = max(0.0, (rms - mean_rms) / std_rms)
        z_zcr = max(0.0, abs(zcr - mean_zcr) / std_zcr)
        raw_score = 0.65 * min(1.0, z_rms / 3.0) + 0.35 * min(1.0, z_zcr / 3.0)
        tag = ""
        if z_rms >= 1.5 and z_zcr >= 1.0:
            tag = f"语调音量突增 +{z_rms:.1f}σ"
        elif z_rms >= 1.8:
            tag = f"音量加重 +{z_rms:.1f}σ"
        elif z_zcr >= 2.0 and not silent_now:
            tag = f"语速/音调突变 +{z_zcr:.1f}σ"
        if not silent_now and silent_streak >= 3:
            raw_score = min(1.0, raw_score + 0.45)
            tag = tag or f"停顿 {silent_streak * 0.5:.1f}s 后新起句"
        if raw_score > prosody[sec]:
            prosody[sec] = round(raw_score, 4)
            if tag:
                reasons[sec] = tag
        silent_streak = silent_streak + 1 if silent_now else 0
    return prosody, is_silent, reasons


def extract_keywords(text: str, custom_keywords: Optional[List[str]] = None, top_k: int = 8) -> List[str]:
    raw = str(text or "").strip()
    if not raw:
        return []
    found: Counter = Counter()
    lower = raw.lower()
    for kw in (custom_keywords or []):
        k = kw.strip()
        if k and k.lower() in lower:
            found[k] += 5
    for cue_list in STAGE_CUES.values():
        for cue in cue_list:
            if len(cue) >= 2 and cue.lower() in lower:
                found[cue] += 3
    for m in re.findall(r"[A-Za-z][A-Za-z0-9_()+\-/]{1,14}", raw):
        if m.lower() not in {"the", "and", "for", "that", "this", "with", "from"}:
            found[m] += 2
    for block in re.findall(r"[\u4e00-\u9fff]{2,14}", raw):
        if len(block) <= 4:
            if block not in _STOP_WORDS:
                found[block] += 1
        else:
            for n in (2, 3, 4):
                for i in range(0, len(block) - n + 1):
                    gram = block[i : i + n]
                    if gram not in _STOP_WORDS and gram[0] not in "的了着过得地之" and gram[-1] not in "的了着过得地之吗呢吧啊":
                        found[gram] += 1
    result: List[str] = []
    for w, _ in found.most_common(top_k * 3):
        if any(w != ex and w in ex for ex in result):
            continue
        result.append(w)
        if len(result) >= top_k:
            break
    return result


def _classify_stage(text: str, pos_ratio: float) -> Tuple[str, List[str], float]:
    lower = text.lower()
    scores = {"concept": 0.0, "practice": 0.0, "summary": 0.0}
    matched: List[str] = []
    for stage, cues in STAGE_CUES.items():
        for cue in cues:
            if cue.lower() in lower:
                scores[stage] += 1.0 if len(cue) >= 2 else 0.4
                if len(cue) >= 2 and cue not in matched:
                    matched.append(cue)
    if pos_ratio <= 0.25:
        scores["concept"] += 0.65
    elif pos_ratio >= 0.72:
        scores["summary"] += 0.65
    else:
        scores["practice"] += 0.45
    best = max(scores, key=lambda k: scores[k])
    imp = min(1.0, 0.34 + 0.14 * len(matched) + 0.08 * scores[best] + (0.08 if len(text) >= 24 else 0.0))
    return best, matched[:6], round(imp, 4)


def analyze_transcript_arc(
    segments: List[Dict[str, Any]],
    duration: float = 0.0,
    custom_keywords: Optional[List[str]] = None,
) -> Dict[str, Any]:
    if not segments:
        return {"milestones": [], "keywords": [], "arcCounts": {"concept": 0, "practice": 0, "summary": 0}, "coreTakeaways": []}

    ordered = sorted(segments, key=lambda s: float(s.get("start", 0.0)))
    total_dur = max(duration, max((float(s.get("end", 0.0)) for s in ordered), default=1.0), 1.0)
    target_sec = 4.0 if total_dur <= 20 else (10.0 if total_dur <= 60 else (20.0 if total_dur <= 240 else 32.0))

    chunks: List[Dict[str, Any]] = []
    cur_s = float(ordered[0].get("start", 0.0))
    cur_e = float(ordered[0].get("end", cur_s + 2.0))
    buf = [str(ordered[0].get("text", "")).strip()]
    for seg in ordered[1:]:
        ss = float(seg.get("start", cur_e))
        se = max(ss + 0.5, float(seg.get("end", ss + 2.0)))
        txt = str(seg.get("text", "")).strip()
        if not txt:
            continue
        if (ss - cur_e >= 2.5) or (cur_e - cur_s >= target_sec) or (len(buf) >= 1 and total_dur <= 20):
            chunks.append({"startSec": round(cur_s, 2), "endSec": round(cur_e, 2), "text": " ".join(buf).strip()})
            cur_s, cur_e, buf = ss, se, [txt]
        else:
            cur_e = max(cur_e, se)
            buf.append(txt)
    if buf:
        chunks.append({"startSec": round(cur_s, 2), "endSec": round(cur_e, 2), "text": " ".join(buf).strip()})

    milestones: List[Dict[str, Any]] = []
    arc_counts = {"concept": 0, "practice": 0, "summary": 0}
    for idx, ch in enumerate(chunks, start=1):
        st, cues, score = _classify_stage(ch["text"], ch["startSec"] / total_dur)
        lower = ch["text"].lower()
        for ck in (custom_keywords or []):
            if ck.strip() and ck.strip().lower() in lower:
                score = min(1.0, score + 0.18)
                if ck.strip() not in cues:
                    cues.append(ck.strip())
        kws = extract_keywords(ch["text"], custom_keywords=custom_keywords, top_k=5)
        arc_counts[st] += 1
        milestones.append(
            {
                "id": idx,
                "startSec": ch["startSec"],
                "endSec": ch["endSec"],
                "timestamp": format_timestamp(ch["startSec"]),
                "stage": st,
                "stageLabel": STAGE_LABELS[st],
                "score": round(score, 4),
                "matchedCues": cues,
                "keywords": kws,
                "text": ch["text"],
            }
        )

    global_kws = extract_keywords(" ".join(c["text"] for c in chunks), custom_keywords=custom_keywords, top_k=12)
    ranked = sorted(milestones, key=lambda m: (1 if m["stage"] == "summary" else 0, m["score"]), reverse=True)
    takeaways = [f"[{m['timestamp']}] {m['text'][:100].strip()}" for m in ranked[:4] if m["text"].strip()]
    return {"milestones": milestones, "keywords": global_kws, "arcCounts": arc_counts, "coreTakeaways": takeaways}


def cross_validate_multimodal(
    video_path: Path,
    segments: List[Dict[str, Any]],
    max_frames: int = 8,
    min_gap_sec: int = 10,
    custom_keywords: Optional[List[str]] = None,
) -> Dict[str, Any]:
    ffmpeg_exe = find_ffmpeg_exe("ffmpeg")
    ffprobe_exe = find_ffmpeg_exe("ffprobe")
    if not ffmpeg_exe:
        raise RuntimeError("未检测到 FFmpeg，请先运行 winget install Gyan.FFmpeg 安装。")

    duration = _probe_duration(video_path, ffprobe_exe)
    visual_pts, max_pts_t = _scan_visual_scene_curve(video_path, ffmpeg_exe, sample_fps=0.5)
    if duration <= 0:
        duration = max(1.0, max_pts_t)
    dur_sec = max(1, int(math.ceil(duration)))

    visual = [0.0] * dur_sec
    for t, sc in visual_pts:
        i = max(0, min(dur_sec - 1, int(round(t))))
        visual[i] = max(visual[i], round(min(1.0, sc * 2.2), 4))

    prosody, is_silent, prosody_reasons = _extract_audio_prosody(video_path, ffmpeg_exe, dur_sec)

    kw_scores = [0.0] * dur_sec
    speech_at_sec = [""] * dur_sec
    for seg in segments:
        txt = str(seg.get("text", "")).strip()
        if not txt:
            continue
        s_i = max(0, min(dur_sec - 1, int(seg.get("start", 0))))
        e_i = max(s_i + 1, min(dur_sec, int(math.ceil(seg.get("end", s_i + 1)))))
        for s in range(s_i, e_i):
            speech_at_sec[s] = (speech_at_sec[s] + " " + txt).strip()
            if any(c in txt for c in ("注意", "重点", "关键", "核心", "总结", "规律", "口诀", "秒解")):
                kw_scores[s] = max(kw_scores[s], 0.7)

    has_subs = len(segments) > 0
    fused = [
        round(min(1.0, (0.40 * visual[t] + 0.30 * prosody[t] + 0.30 * kw_scores[t]) if has_subs else (0.55 * visual[t] + 0.45 * prosody[t])) * (0.25 if (is_silent[t] and visual[t] < 0.08 and kw_scores[t] == 0.0) else 1.0), 4)
        for t in range(dur_sec)
    ]

    junk: List[Dict[str, Any]] = []
    st_idx: Optional[int] = None
    for t in range(dur_sec):
        low = is_silent[t] and visual[t] < 0.08 and kw_scores[t] == 0.0
        if low and st_idx is None:
            st_idx = t
        elif not low and st_idx is not None:
            if t - st_idx >= 4:
                junk.append({"start": st_idx, "end": t, "startLabel": format_timestamp(st_idx), "endLabel": format_timestamp(t), "durationSec": t - st_idx})
            st_idx = None
    if st_idx is not None and dur_sec - st_idx >= 4:
        junk.append({"start": st_idx, "end": dur_sec, "startLabel": format_timestamp(st_idx), "endLabel": format_timestamp(dur_sec), "durationSec": dur_sec - st_idx})

    arc = analyze_transcript_arc(segments, duration=duration, custom_keywords=custom_keywords)
    slots: List[Dict[str, Any]] = []
    pruned: List[Dict[str, Any]] = []

    if has_subs and arc["milestones"]:
        eff_gap = max(2, min(min_gap_sec, max(2, dur_sec // max(1, len(arc["milestones"]) + 1))))
        vis_peaks = [t for t in range(dur_sec) if visual[t] >= 0.22]
        used_peaks = set()
        for m in sorted(arc["milestones"], key=lambda x: x["score"], reverse=True):
            if len(slots) >= max_frames:
                break
            lo = max(0, int(math.floor(m["startSec"] - 8.0)))
            hi = min(dur_sec - 1, int(math.ceil(max(m["endSec"], m["startSec"] + 1.5) + 8.0)))
            near = [t for t in vis_peaks if lo <= t <= hi]
            if near:
                best = max(near, key=lambda t: visual[t] + 0.2 * prosody[t])
                snap_t = float(best)
                alignment = "confirmed"
                used_peaks.add(best)
                reasons = [f"音画双重确认（视觉 {visual[best]:.2f}）"]
            else:
                snap_t = min(float(dur_sec - 1), m["startSec"] + min(2.0, max(0.2, (m["endSec"] - m["startSec"]) * 0.35)))
                alignment = "audio_priority"
                reasons = ["音频优先锚定（冲突时信任音频）"]
            if any(abs(snap_t - s["timestamp"]) < eff_gap for s in slots):
                continue
            si = max(0, min(dur_sec - 1, int(round(snap_t))))
            if prosody_reasons[si]:
                reasons.append(prosody_reasons[si])
            if m["matchedCues"]:
                reasons.append("线索词：" + "、".join(m["matchedCues"][:3]))
            slots.append(
                {
                    "timestamp": round(snap_t, 2),
                    "startSec": m["startSec"],
                    "endSec": m["endSec"],
                    "stage": m["stage"],
                    "alignment": alignment,
                    "attentionScore": round(max(fused[si], m["score"]), 4),
                    "visualScore": visual[si],
                    "prosodyScore": prosody[si],
                    "triggerReasons": reasons,
                    "matchedKeywords": m["keywords"],
                    "speechSegment": m["text"],
                }
            )
        for vt in vis_peaks:
            if vt not in used_peaks and all(abs(vt - s["timestamp"]) >= 6.0 for s in slots):
                pruned.append({"timestamp": float(vt), "timestampLabel": format_timestamp(vt), "visualScore": visual[vt], "reason": "纯画面变动无对应音频重点，已降噪"})
    else:
        ranked_t = sorted(range(dur_sec), key=lambda t: fused[t], reverse=True)
        picked: List[int] = []
        eff_gap = max(2, min(min_gap_sec, max(2, dur_sec // max(1, max_frames))))
        for t in ranked_t:
            if len(picked) >= max_frames:
                break
            if all(abs(t - s) >= eff_gap for s in picked):
                picked.append(t)
        for sec in sorted(picked):
            reasons = []
            if visual[sec] >= 0.16:
                reasons.append(f"画面突变 {visual[sec]:.2f}")
            if prosody_reasons[sec]:
                reasons.append(prosody_reasons[sec])
            if not reasons:
                reasons.append("开篇/锚点关键帧")
            slots.append(
                {
                    "timestamp": float(sec),
                    "startSec": max(0.0, float(sec - 3)),
                    "endSec": min(duration, float(sec + 4)),
                    "stage": "concept" if sec <= duration * 0.25 else ("summary" if sec >= duration * 0.72 else "practice"),
                    "alignment": "visual_prosody",
                    "attentionScore": fused[sec],
                    "visualScore": visual[sec],
                    "prosodyScore": prosody[sec],
                    "triggerReasons": reasons,
                    "matchedKeywords": [],
                    "speechSegment": speech_at_sec[sec],
                }
            )

    slots.sort(key=lambda x: x["timestamp"])
    for idx, sl in enumerate(slots, start=1):
        sl["id"] = idx
        sl["timestampLabel"] = format_timestamp(sl["timestamp"])

    saved_frames = max(0, dur_sec - len(slots))
    junk_sec = sum(j["durationSec"] for j in junk)
    return {
        "ffmpegExe": ffmpeg_exe,
        "duration": round(duration, 2),
        "hasSubtitles": has_subs,
        "arc": arc,
        "selectedSlots": slots,
        "prunedVisualNoise": pruned[:20],
        "junkSegments": junk,
        "tokenSavings": {
            "baselineFrames1Fps": dur_sec,
            "selectedFrames": len(slots),
            "baselineVisualTokens": dur_sec * ESTIMATED_TOKENS_PER_FRAME,
            "selectedVisualTokens": len(slots) * ESTIMATED_TOKENS_PER_FRAME,
            "savedVisualTokens": saved_frames * ESTIMATED_TOKENS_PER_FRAME,
            "tokenSavedPercent": round((saved_frames / max(1, dur_sec)) * 100.0, 2),
            "junkRemovedSec": junk_sec,
            "junkRemovedPercent": round((junk_sec / max(1, dur_sec)) * 100.0, 2),
            "llmTokensUsedInPrefilter": 0,
        },
    }


def capture_original_frames(
    ffmpeg_exe: str,
    video_path: Path,
    selected_slots: List[Dict[str, Any]],
    images_dir: Path,
) -> List[Dict[str, Any]]:
    images_dir.mkdir(parents=True, exist_ok=True)
    frames: List[Dict[str, Any]] = []
    for idx, slot in enumerate(selected_slots, start=1):
        ts = max(0.0, float(slot["timestamp"]))
        label = str(slot.get("timestampLabel") or format_timestamp(ts))
        fname = f"frame_{idx:02d}_{label.replace(':', '-')}.jpg"
        fpath = images_dir / fname
        cmd = [
            ffmpeg_exe, "-hide_banner", "-loglevel", "error", "-y",
            "-ss", f"{ts:.2f}", "-i", str(video_path),
            "-frames:v", "1", "-vf", "scale='min(1280,iw)':-2", "-q:v", "3", str(fpath),
        ]
        subprocess.run(cmd, capture_output=True, text=True, check=False)
        fr = dict(slot)
        fr["id"] = idx
        fr["timestampLabel"] = label
        fr["fileName"] = fname
        fr["imagePath"] = str(fpath)
        fr["enabled"] = True
        frames.append(fr)
    return frames


def _timestamp_to_sec(label: str) -> float:
    parts = str(label or "").strip().split(":")
    try:
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
        if len(parts) == 2:
            return int(parts[0]) * 60 + float(parts[1])
        return float(label)
    except (TypeError, ValueError):
        return 0.0


def _sanitize_mermaid_label(text: str, max_len: int = 28) -> str:
    cleaned = re.sub(r"[\r\n`]+", " ", str(text or "")).replace('"', "'").replace("[", "(").replace("]", ")")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) > max_len:
        cleaned = cleaned[: max_len - 1].rstrip() + "…"
    return cleaned or "关键节点"


def _clean_mnemonic_text(val: Any) -> str:
    s = str(val or "").strip()
    if s.lower() in {"", "无", "暂无", "none", "n/a", "null", "-", "—", "没有"}:
        return ""
    return s


def select_vision_inspect_indices(
    frames: List[Dict[str, Any]],
    vision_mode: str = "selective",
    max_vision_frames: int = 3,
) -> List[int]:
    """按视觉模式选择真正需要喂给多模态模型的帧索引，同时在 frames 上标记 inspectRecommended。

    - zero_vision: 返回 []（0 视觉 Token；高清原图仍保留用于按时间戳插图）
    - full       : 返回全部帧索引
    - selective  : 默认挑选 1–3 张视觉变化/注意力最高且时间跨度均衡的代表帧
    """
    n = len(frames)
    mode = str(vision_mode or "selective").strip().lower()
    if mode not in {"zero_vision", "selective", "full"}:
        mode = "selective"

    if n == 0 or mode == "zero_vision":
        for f in frames:
            f["inspectRecommended"] = False
        return []

    if mode == "full" or max_vision_frames >= n:
        for f in frames:
            f["inspectRecommended"] = True
        return list(range(n))

    k = max(1, min(n, int(max_vision_frames)))
    scores = [
        0.7 * float(f.get("visualScore", 0.0)) + 0.3 * float(f.get("attentionScore", 0.0))
        for f in frames
    ]
    chosen: List[int] = []
    # 将时间轴均分为 k 个槽位，在每个槽位内选得分最高的帧以兼顾前中后结构
    for b in range(k):
        lo = int(math.floor(b * n / k))
        hi = int(math.floor((b + 1) * n / k))
        if hi <= lo:
            hi = min(n, lo + 1)
        cand = [i for i in range(lo, hi) if i not in chosen]
        if cand:
            chosen.append(max(cand, key=lambda idx: (scores[idx], -idx)))
    if len(chosen) < k:
        rest = sorted((i for i in range(n) if i not in chosen), key=lambda idx: scores[idx], reverse=True)
        chosen.extend(rest[: k - len(chosen)])
    chosen = sorted(set(chosen))
    chosen_set = set(chosen)
    for i, f in enumerate(frames):
        f["inspectRecommended"] = i in chosen_set
    return chosen


def build_logic_diagram(points: List[Dict[str, Any]], title: str = "") -> Dict[str, Any]:
    """根据按时间排列的关键节点自动构建结构化节点/边及合法 Mermaid flowchart。"""
    active = [p for p in (points or []) if p.get("enabled", True) is not False]
    ordered = sorted(
        active,
        key=lambda p: (
            int(p.get("frameIndex", 0)),
            _timestamp_to_sec(str(p.get("timestamp", ""))),
            int(p.get("id", 0)),
        ),
    )
    if not ordered:
        lbl = _sanitize_mermaid_label(title or "视频核心主题", 28)
        return {
            "nodes": [{"id": "N1", "label": lbl, "stage": "concept"}],
            "edges": [],
            "mermaid": f'flowchart TD\n    N1["{lbl}"]',
        }

    nodes: List[Dict[str, str]] = []
    edges: List[Dict[str, str]] = []
    lines = ["flowchart TD"]
    for idx, p in enumerate(ordered[:12], start=1):
        nid = f"N{idx}"
        ts = str(p.get("timestamp") or "").strip()
        raw_title = str(p.get("title") or p.get("summary") or f"节点 {idx}").strip()
        label = _sanitize_mermaid_label(f"{ts + ' ' if ts else ''}{raw_title}", max_len=28)
        st = str(p.get("stage") or "practice").strip().lower()
        if st not in STAGE_LABELS:
            st = "practice"
        nodes.append({"id": nid, "label": label, "stage": st})
        lines.append(f'    {nid}["{label}"]')
        if idx > 1:
            edges.append({"from": f"N{idx - 1}", "to": nid, "label": ""})
            lines.append(f"    N{idx - 1} --> {nid}")
    return {"nodes": nodes, "edges": edges, "mermaid": "\n".join(lines)}


def build_narrative_flow(points: List[Dict[str, Any]]) -> List[str]:
    """生成从 1 到 N 连贯推进的全片行文脉络。"""
    active = [p for p in (points or []) if p.get("enabled", True) is not False]
    ordered = sorted(
        active,
        key=lambda p: (
            int(p.get("frameIndex", 0)),
            _timestamp_to_sec(str(p.get("timestamp", ""))),
            int(p.get("id", 0)),
        ),
    )
    flow: List[str] = []
    for p in ordered:
        ts = str(p.get("timestamp") or "").strip()
        title = str(p.get("title") or "关键节点").strip()
        desc = str(p.get("summary") or "").strip()
        if not desc:
            kps = p.get("keyPoints") or []
            if isinstance(kps, list) and kps:
                desc = str(kps[0]).strip()
            else:
                desc = str(p.get("contextBridge") or p.get("speechNote") or p.get("drawnMark") or "").strip()
        desc = re.sub(r"\s+", " ", desc)[:72]
        prefix = f"[{ts}] " if ts else ""
        flow.append(f"{prefix}{title}：{desc}" if desc else f"{prefix}{title}")
    return flow


def refine_annotations(
    raw_points: List[Dict[str, Any]],
    frames: List[Dict[str, Any]],
    segments: List[Dict[str, Any]],
    arc: Dict[str, Any],
    custom_keywords: Optional[List[str]] = None,
    title: str = "",
) -> Dict[str, Any]:
    if segments:
        aligned = align_transcript_to_frames(segments, frames)
        for f, af in zip(frames, aligned):
            if not f.get("speechSegment"):
                f["speechSegment"] = af.get("speechSegment", "")

    points = list(raw_points)
    if not points:
        for i, f in enumerate(frames):
            st = str(f.get("stage") or "practice")
            kind = "problem" if st == "concept" else ("speech" if st == "summary" else "step")
            speech = str(f.get("speechSegment") or "").strip()
            reasons_text = " / ".join(f.get("triggerReasons") or [])
            kp_default = speech[:120] if speech else (reasons_text or "画面关键节点（可按需精读原图补充）")
            points.append(
                {
                    "id": i + 1,
                    "frameIndex": i,
                    "timestamp": f["timestampLabel"],
                    "kind": kind,
                    "stage": st,
                    "alignment": f.get("alignment", "confirmed"),
                    "keywords": f.get("matchedKeywords") or [],
                    "bbox": [0.06, 0.14, 0.94, 0.86],
                    "title": f"{STAGE_LABELS.get(st, '节点')} · {f['timestampLabel']}",
                    "frameSummary": f"关键帧截图（{f['timestampLabel']}）：{speech[:60] if speech else '画面切换节点'}",
                    "keyPoints": [kp_default],
                    "mnemonic": "",
                    "contextBridge": speech,
                    "boardText": f"真实原画面已保存：images/{f['fileName']}",
                    "drawnMark": reasons_text or "画面关键节点（可按需精读原图补充）",
                    "speechNote": speech,
                    "summary": speech[:48] or f"{STAGE_LABELS.get(st, '节点')} {f['timestampLabel']}",
                    "enabled": True,
                }
            )

    all_kws: Counter = Counter()
    for k in arc.get("keywords", []):
        all_kws[k] += 3
    arc_counts = {"concept": 0, "practice": 0, "summary": 0}
    mnemonics: List[str] = []
    seen_mnem = set()

    for idx, p in enumerate(points, start=1):
        p["id"] = idx
        fidx = max(0, min(len(frames) - 1, int(p.get("frameIndex", 0)))) if frames else 0
        p["frameIndex"] = fidx
        fr = frames[fidx] if frames else {}
        if not p.get("speechNote") and fr.get("speechSegment"):
            p["speechNote"] = fr["speechSegment"]
        if not p.get("frameSummary"):
            p["frameSummary"] = str(p.get("boardText") or p.get("summary") or f"时间点 {p.get('timestamp') or fr.get('timestampLabel', '')} 关键画面").strip()
        if not p.get("keyPoints"):
            dm = str(p.get("drawnMark") or p.get("summary") or "").strip()
            p["keyPoints"] = [dm] if dm else []
        if "contextBridge" not in p:
            p["contextBridge"] = str(p.get("speechNote") or "").strip()
        mnem = _clean_mnemonic_text(p.get("mnemonic"))
        p["mnemonic"] = mnem
        if mnem and mnem not in seen_mnem:
            seen_mnem.add(mnem)
            mnemonics.append(mnem)

        st = str(p.get("stage") or fr.get("stage") or "practice")
        if st not in STAGE_LABELS:
            st = "practice"
        p["stage"] = st
        p["enabled"] = bool(p.get("enabled", True))
        if not p.get("keywords"):
            p["keywords"] = extract_keywords(
                f"{p.get('title', '')} {p.get('speechNote', '')}",
                custom_keywords=custom_keywords,
                top_k=4,
            )
        for k in p["keywords"]:
            all_kws[k] += 2
        if p["enabled"]:
            arc_counts[st] += 1

    takeaways = list(arc.get("coreTakeaways") or [])
    if not takeaways:
        takeaways = [f"[{p['timestamp']}] {(p.get('summary') or p.get('title'))[:90]}" for p in points[:4]]
    exec_summary = str(takeaways[0] if takeaways else (title or "")).strip()
    narrative_flow = build_narrative_flow(points)
    logic_diagram = build_logic_diagram(points, title=title)
    return {
        "attentionPoints": points,
        "keywords": [w for w, _ in all_kws.most_common(12)],
        "arcCounts": arc_counts,
        "coreTakeaways": takeaways[:5],
        "executiveSummary": exec_summary,
        "narrativeFlow": narrative_flow,
        "mnemonics": mnemonics,
        "logicDiagram": logic_diagram,
    }
