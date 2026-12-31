"""字幕优先（Caption-First）解析与 ASR 兜底模块（纯 Python 3 标准库）。

借鉴 Enyu-Liu/video-to-notes-skill 与 BiliNote 策略：
1. 优先复用平台原生/AI 字幕或本地伴随 .srt / .vtt 文件（0 算力、秒级拿到全文）
2. 无字幕时按顺序探测本地 faster-whisper / whisper 或 OpenAI Whisper API
3. 按每帧时间区间 [startSec, endSec] 将原话精准对齐到对应原图帧
"""

import importlib.util
import mimetypes
import os
import re
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Dict, List, Tuple


def detect_asr_engines() -> Dict[str, bool]:
    return {
        "fasterWhisper": importlib.util.find_spec("faster_whisper") is not None,
        "openaiWhisper": importlib.util.find_spec("whisper") is not None,
        "openaiApi": bool(os.getenv("OPENAI_API_KEY", "").strip()),
        "srtImport": True,
    }


def format_timestamp(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    hours, rem = divmod(total, 3600)
    mins, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours:02d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def _timecode_to_seconds(tc: str) -> float:
    cleaned = tc.strip().replace(",", ".")
    parts = cleaned.split(":")
    try:
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
        if len(parts) == 2:
            return int(parts[0]) * 60 + float(parts[1])
        return max(0.0, float(cleaned))
    except ValueError:
        return 0.0


def parse_subtitles(subtitle_text: str) -> List[Dict[str, Any]]:
    """解析 .srt / .vtt 字幕或 `[00:12] 文本` 格式逐字稿。"""
    raw = (subtitle_text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not raw:
        return []
    if raw.upper().startswith("WEBVTT"):
        raw = re.sub(r"^WEBVTT[^\n]*\n+", "", raw, flags=re.IGNORECASE).strip()

    segments: List[Dict[str, Any]] = []
    if "-->" in raw:
        blocks = re.split(r"\n\s*\n", raw)
        arrow_re = re.compile(
            r"(\d{1,2}:\d{2}(?::\d{2})?(?:[,.]\d{1,3})?)\s*-->\s*(\d{1,2}:\d{2}(?::\d{2})?(?:[,.]\d{1,3})?)"
        )
        for block in blocks:
            lines = [ln.strip() for ln in block.split("\n") if ln.strip()]
            if not lines:
                continue
            time_idx = -1
            match = None
            for i, ln in enumerate(lines):
                m = arrow_re.search(ln)
                if m:
                    time_idx = i
                    match = m
                    break
            if time_idx == -1 or match is None:
                continue
            start_s = _timecode_to_seconds(match.group(1))
            end_s = max(start_s, _timecode_to_seconds(match.group(2)))
            text = re.sub(r"<[^>]+>", "", " ".join(lines[time_idx + 1 :])).strip()
            if text:
                segments.append({"start": round(start_s, 2), "end": round(end_s, 2), "text": text})
        if segments:
            return segments

    line_re = re.compile(r"^[\[\(]?(\d{1,2}:\d{2}(?::\d{2})?)[\]\)]?\s*[-—:：]?\s*(.+)$")
    parsed_lines: List[Dict[str, Any]] = []
    for ln in raw.split("\n"):
        s = ln.strip()
        if not s:
            continue
        m = line_re.match(s)
        if m:
            t = _timecode_to_seconds(m.group(1))
            parsed_lines.append({"start": round(t, 2), "end": round(t + 8.0, 2), "text": m.group(2).strip()})
        elif parsed_lines:
            parsed_lines[-1]["text"] += " " + s
        else:
            parsed_lines.append({"start": 0.0, "end": 10.0, "text": s})

    for i in range(len(parsed_lines) - 1):
        if parsed_lines[i + 1]["start"] > parsed_lines[i]["start"]:
            parsed_lines[i]["end"] = parsed_lines[i + 1]["start"]
    return parsed_lines


_FILLER_CLAUSE_RE = re.compile(
    r"^(?:(?:嗯+|呃+|啊+|哦+|噢+|额+|那个|然后呢|就是说|对吧|你知道吗|那那个|这个这个|uh+|um+|you know)[，,。、\s]*)+",
    flags=re.IGNORECASE,
)
_FILLER_TAIL_RE = re.compile(
    r"(?:[，,、\s]+(?:嗯+|呃+|啊+|哦+|对吧|你知道吗|就是说|uh+|um+|you know))+$",
    flags=re.IGNORECASE,
)
_SCREENSHOT_PLACEHOLDER_RE = re.compile(
    r"(?:\*?Screenshot-\[|\[screenshot\s*[:：]\s*)(\d{1,2}:\d{2}(?::\d{2})?)\]",
    flags=re.IGNORECASE,
)


def _strip_edge_fillers(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    if not cleaned:
        return ""
    # 不破坏包含代码赋值/公式符号的短行
    if not re.search(r"[=;{}()<>]", cleaned):
        cleaned = _FILLER_CLAUSE_RE.sub("", cleaned).strip()
        cleaned = _FILLER_TAIL_RE.sub("", cleaned).strip()
        cleaned = re.sub(r"([，,。、])\1+", r"\1", cleaned)
    return cleaned.strip("，,、 ")


def clean_transcript_segments(
    segments: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """本地清洗口播/滚动字幕：去重重叠行、剔除口语停顿词、合并相邻短句，零 Token 压缩输入。"""
    raw_count = len(segments)
    raw_chars = sum(len(str(s.get("text") or "").strip()) for s in segments)
    if not segments:
        return [], {
            "rawChars": 0,
            "cleanedChars": 0,
            "savedChars": 0,
            "textSavedPercent": 0.0,
            "rawSegmentCount": 0,
            "cleanedSegmentCount": 0,
        }

    ordered = sorted(segments, key=lambda s: float(s.get("start", 0.0)))
    deduped: List[Dict[str, Any]] = []
    for seg in ordered:
        start_s = round(max(0.0, float(seg.get("start", 0.0))), 2)
        end_s = round(max(start_s, float(seg.get("end", start_s + 1.0))), 2)
        txt = _strip_edge_fillers(str(seg.get("text") or ""))
        if not txt:
            continue

        if deduped:
            prev = deduped[-1]
            p_txt = prev["text"]
            if txt == p_txt or (len(txt) >= 4 and txt in p_txt):
                prev["end"] = max(prev["end"], end_s)
                continue
            if len(p_txt) >= 4 and txt.startswith(p_txt):
                prev["text"] = txt
                prev["end"] = max(prev["end"], end_s)
                continue
            # 处理 YouTube 自动字幕常见的滚动前缀重叠
            max_ov = min(len(p_txt), len(txt), 40)
            overlap = 0
            for k in range(max_ov, 3, -1):
                if p_txt.endswith(txt[:k]):
                    overlap = k
                    break
            if overlap >= 4:
                trimmed = _strip_edge_fillers(txt[overlap:])
                if not trimmed:
                    prev["end"] = max(prev["end"], end_s)
                    continue
                txt = trimmed

        deduped.append({"start": start_s, "end": end_s, "text": txt})

    merged: List[Dict[str, Any]] = []
    for seg in deduped:
        if (
            merged
            and seg["start"] - merged[-1]["end"] <= 1.5
            and len(merged[-1]["text"]) + len(seg["text"]) + 1 <= 85
        ):
            sep = " " if (merged[-1]["text"][-1:].isascii() and seg["text"][:1].isascii()) else "，"
            if merged[-1]["text"][-1:] in "，。！？；,.!?;":
                sep = ""
            merged[-1]["text"] = f"{merged[-1]['text']}{sep}{seg['text']}"
            merged[-1]["end"] = max(merged[-1]["end"], seg["end"])
        else:
            merged.append(dict(seg))

    cleaned_chars = sum(len(s["text"]) for s in merged)
    saved_chars = max(0, raw_chars - cleaned_chars)
    saved_pct = round((saved_chars / max(1, raw_chars)) * 100.0, 2) if raw_chars > 0 else 0.0
    return merged, {
        "rawChars": raw_chars,
        "cleanedChars": cleaned_chars,
        "savedChars": saved_chars,
        "textSavedPercent": saved_pct,
        "rawSegmentCount": raw_count,
        "cleanedSegmentCount": len(merged),
    }


def extract_screenshot_placeholders(text: str) -> List[float]:
    """解析 BiliNote 风格截图占位符（如 *Screenshot-[01:23] 或 [screenshot:01:02:03]）。"""
    seen = set()
    timestamps: List[float] = []
    for match in _SCREENSHOT_PLACEHOLDER_RE.finditer(str(text or "")):
        sec = round(_timecode_to_seconds(match.group(1)), 2)
        if sec not in seen:
            seen.add(sec)
            timestamps.append(sec)
    timestamps.sort()
    return timestamps


def align_transcript_to_frames(
    segments: List[Dict[str, Any]],
    frames: List[Dict[str, Any]],
    duration: float = 0.0,
) -> List[Dict[str, Any]]:
    """按每帧时间区间 [startSec, endSec] 把原话挂载到对应关键帧。"""
    if not frames:
        return []
    out = [dict(f) for f in frames]
    total = len(out)
    for i, f in enumerate(out):
        ts = float(f.get("timestamp", 0.0))
        if f.get("startSec") is None:
            f["startSec"] = 0.0 if i == 0 else round((float(out[i - 1].get("timestamp", 0.0)) + ts) / 2.0, 2)
        if f.get("endSec") is None:
            if i < total - 1:
                f["endSec"] = round((ts + float(out[i + 1].get("timestamp", ts + 10.0))) / 2.0, 2)
            else:
                max_seg = max((float(s.get("end", 0.0)) for s in segments), default=0.0)
                f["endSec"] = round(max(duration, ts + 15.0, max_seg), 2)

    for f in out:
        fs = float(f.get("startSec", 0.0))
        fe = float(f.get("endSec", fs + 10.0))
        matched: List[str] = []
        for seg in segments:
            ss = float(seg.get("start", 0.0))
            se = float(seg.get("end", ss))
            mid = (ss + se) / 2.0
            if (ss < fe and se > fs) or (fs <= mid <= fe):
                txt = str(seg.get("text", "")).strip()
                if txt and txt not in matched:
                    matched.append(txt)
        if matched:
            f["speechSegment"] = " ".join(matched).strip()
    return out


def _call_openai_whisper_api(video_path: Path) -> List[Dict[str, Any]]:
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("未配置 OPENAI_API_KEY。")
    base_url = (os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").strip() or "https://api.openai.com/v1").rstrip("/")
    model = os.getenv("OPENAI_ASR_MODEL", "whisper-1").strip() or "whisper-1"
    boundary = f"----VisionNote{uuid.uuid4().hex}"
    mime_type = mimetypes.guess_type(str(video_path))[0] or "application/octet-stream"
    file_bytes = video_path.read_bytes()

    parts = [
        f'--{boundary}\r\nContent-Disposition: form-data; name="model"\r\n\r\n{model}\r\n'.encode("utf-8"),
        f'--{boundary}\r\nContent-Disposition: form-data; name="response_format"\r\n\r\nsrt\r\n'.encode("utf-8"),
        (
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{video_path.name}"\r\n'
            f"Content-Type: {mime_type}\r\n\r\n"
        ).encode("utf-8")
        + file_bytes
        + f"\r\n--{boundary}--\r\n".encode("utf-8"),
    ]
    req = urllib.request.Request(
        f"{base_url}/audio/transcriptions",
        data=b"".join(parts),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            srt_text = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as err:
        detail = err.read().decode("utf-8", errors="replace")[:240]
        raise RuntimeError(f"Whisper API 失败（HTTP {err.code}）：{detail}") from err
    return parse_subtitles(srt_text)


def transcribe_video(video_path: Path, engine: str = "auto", model_size: str = "small") -> Dict[str, Any]:
    caps = detect_asr_engines()
    chosen = engine.strip().lower()
    if chosen == "auto":
        if caps["fasterWhisper"]:
            chosen = "faster-whisper"
        elif caps["openaiWhisper"]:
            chosen = "whisper"
        elif caps["openaiApi"]:
            chosen = "openai-api"
        else:
            raise RuntimeError("未检测到本地或云端 ASR 引擎（可安装 faster-whisper 或配置 OPENAI_API_KEY）。")

    if chosen == "faster-whisper":
        from faster_whisper import WhisperModel  # type: ignore

        model = WhisperModel(model_size, device="cpu", compute_type="int8")
        raw_segments, _info = model.transcribe(str(video_path), vad_filter=True)
        segments = [
            {"start": round(float(s.start), 2), "end": round(float(s.end), 2), "text": s.text.strip()}
            for s in raw_segments
            if s.text and s.text.strip()
        ]
    elif chosen == "whisper":
        import whisper  # type: ignore

        model = whisper.load_model(model_size)
        result = model.transcribe(str(video_path))
        segments = [
            {"start": round(float(s["start"]), 2), "end": round(float(s["end"]), 2), "text": str(s["text"]).strip()}
            for s in result.get("segments", [])
            if str(s.get("text", "")).strip()
        ]
    elif chosen == "openai-api":
        segments = _call_openai_whisper_api(video_path)
    else:
        raise RuntimeError(f"不支持的 ASR 引擎：{chosen}")

    return {
        "engine": chosen,
        "segmentCount": len(segments),
        "segments": segments,
        "transcript": "\n".join(f"[{format_timestamp(s['start'])}] {s['text']}" for s in segments),
    }
