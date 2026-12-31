"""输入接入层：混合路径/文件夹/URL 展开、伴随字幕自动发现、yt-dlp 合规下载。"""

import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

VIDEO_EXTS = {".mp4", ".webm", ".mov", ".mkv", ".m4v"}


def find_ffmpeg_exe(name: str = "ffmpeg") -> Optional[str]:
    found = shutil.which(name)
    if found:
        return found
    local_app = os.getenv("LOCALAPPDATA")
    if local_app:
        pkg_root = Path(local_app) / "Microsoft" / "WinGet" / "Packages"
        if pkg_root.is_dir():
            for exe in pkg_root.glob(f"Gyan.FFmpeg*/**/{name}.exe"):
                return str(exe)
    return None


def find_node_bin() -> Optional[str]:
    found = shutil.which("node")
    if found:
        return found
    for candidate in (Path(r"D:\node.exe"), Path(r"C:\Program Files\nodejs\node.exe")):
        if candidate.is_file():
            return str(candidate)
    return None


def is_url(target: str) -> bool:
    t = target.strip().lower()
    return t.startswith("http://") or t.startswith("https://")


def expand_targets(raw_targets: List[str]) -> List[Dict[str, str]]:
    """展开混合输入的 URL、本地视频文件与本地文件夹。"""
    items: List[Dict[str, str]] = []
    seen = set()
    for raw in raw_targets:
        t = str(raw or "").strip().strip('"').strip("'")
        if not t:
            continue
        if is_url(t):
            if t not in seen:
                seen.add(t)
                items.append({"kind": "url", "target": t})
            continue
        p = Path(t).expanduser().resolve()
        if p.is_dir():
            for child in sorted(p.iterdir()):
                if child.is_file() and child.suffix.lower() in VIDEO_EXTS:
                    key = str(child)
                    if key not in seen:
                        seen.add(key)
                        items.append({"kind": "local_video", "target": key})
        else:
            key = str(p)
            if key not in seen:
                seen.add(key)
                items.append({"kind": "local_video", "target": key})
    return items


def find_companion_subtitle(video_path: Path) -> Optional[Path]:
    """自动发现本地视频同目录下的伴随 .srt / .vtt 字幕文件。"""
    stem = video_path.stem
    for ext in (".srt", ".vtt"):
        exact = video_path.with_suffix(ext)
        if exact.is_file():
            return exact
        matches = sorted(video_path.parent.glob(f"{stem}*{ext}"))
        if matches:
            return matches[0]
    return None


def download_video_url(
    url: str,
    out_dir: Path,
    max_height: int = 720,
    allow_playlist: bool = False,
) -> Tuple[Path, Optional[Path]]:
    """调用 yt-dlp 合规下载公开视频及字幕；遇登录/反机器人验证立即报错停止。"""
    if importlib.util.find_spec("yt_dlp") is None:
        raise RuntimeError("未安装 yt-dlp，请运行：python -m pip install -U yt-dlp")
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
    ]
    if not allow_playlist:
        cmd.append("--no-playlist")
    cmd.extend([
        "--remote-components",
        "ejs:github",
        "--write-subs",
        "--write-auto-subs",
        "--sub-lang",
        "zh-Hans,zh-Hant,en",
        "--convert-subs",
        "srt",
        "-f",
        f"bv*[height<={max(240, max_height)}][ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b",
        "--merge-output-format",
        "mp4",
        "--print",
        "after_move:filepath",
        "-o",
        str(out_dir / "%(title)s [%(id)s].%(ext)s"),
        url,
    ])
    ffmpeg_exe = find_ffmpeg_exe("ffmpeg")
    if ffmpeg_exe:
        cmd.extend(["--ffmpeg-location", str(Path(ffmpeg_exe).parent)])
    node_bin = find_node_bin()
    if node_bin:
        cmd.extend(["--js-runtimes", f"node:{node_bin}"])

    proc = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=240)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "下载失败").strip()[-500:]
        raise RuntimeError(f"yt-dlp 下载失败（若提示登录或反机器人验证，请先手动保存视频到本地再拖入）：{err}")

    files = [Path(ln.strip()) for ln in (proc.stdout or "").splitlines() if ln.strip() and Path(ln.strip()).is_file()]
    video_file = next((p for p in files if p.suffix.lower() in VIDEO_EXTS), None)
    if not video_file:
        raise RuntimeError("下载命令已结束，但未找到生成的视频文件。")
    sub_file = find_companion_subtitle(video_file)
    return video_file, sub_file
