"""视界笔记 (Vision-Note) 无界面命令行入口。"""

import argparse
import json
import sys
from pathlib import Path

from . import APP_NAME, __version__
from .asr import detect_asr_engines
from .ingest import find_ffmpeg_exe
from .patterns import list_patterns
from .pipeline import archive_batch
from .providers import probe_ollama, resolve_provider_config, resolve_vision_mode
from .vault import VisionNoteVault


def main() -> None:
    parser = argparse.ArgumentParser(prog="vision-note", description=f"{APP_NAME} v{__version__} — 无界面视频归档引擎")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_arch = sub.add_parser("archive", help="一键批量归档 1–N 个视频文件、文件夹或公开 URL")
    p_arch.add_argument("targets", nargs="+", help="视频路径、文件夹或在线 URL")
    p_arch.add_argument("--pattern", default="auto", help="模板：auto/lecture/trading/tutorial/general")
    p_arch.add_argument("--max-frames", type=int, default=8)
    p_arch.add_argument("--min-gap", type=int, default=10)
    p_arch.add_argument("--keywords", default=None, help="逗号分隔关键词")
    p_arch.add_argument("--use-asr", action="store_true")
    p_arch.add_argument("--vision-mode", choices=["selective", "zero_vision", "full"], default="selective", help="读图模式")
    p_arch.add_argument("--max-vision-frames", type=int, default=3, help="selective 模式最多看图帧数")
    p_arch.add_argument("--title", default="", help="跨视频总文档标题")

    p_rr = sub.add_parser("rerender", help="用最新模板重渲已归档笔记")
    p_rr.add_argument("id", help="笔记 ID")

    p_srch = sub.add_parser("search", help="按关键词优先检索归档库")
    p_srch.add_argument("query", nargs="?", default="")
    p_srch.add_argument("--stage", default="")

    p_syn = sub.add_parser("synthesize", help="合并多篇笔记生成跨视频总文档")
    p_syn.add_argument("--ids", nargs="*", default=[])
    p_syn.add_argument("--query", default="")
    p_syn.add_argument("--title", default="")

    p_cln = sub.add_parser("cleanup", help="阅后一键删除原视频源文件（保留原图与文档）")
    p_cln.add_argument("ids", nargs="+")
    p_cln.add_argument("--confirm-external", action="store_true")

    sub.add_parser("status", help="检查环境、模型路由与归档库统计")

    args = parser.parse_args()
    vault = VisionNoteVault()
    try:
        if args.cmd == "status":
            cfg = resolve_provider_config()
            vmode, vmax = resolve_vision_mode()
            out = {
                "app": APP_NAME,
                "version": __version__,
                "provider": {"mode": cfg["mode"], "provider": cfg["provider"], "model": cfg["model"]},
                "visionMode": {"mode": vmode, "maxVisionFrames": vmax},
                "ollamaReachable": probe_ollama(),
                "ffmpegAvailable": bool(find_ffmpeg_exe("ffmpeg")),
                "asrEngines": detect_asr_engines(),
                "patterns": list_patterns(),
                "vault": vault.stats(),
            }
        elif args.cmd == "archive":
            kws = [k.strip() for k in args.keywords.split(",") if k.strip()] if args.keywords else None
            out = archive_batch(
                vault=vault,
                raw_targets=args.targets,
                pattern=args.pattern,
                max_frames=args.max_frames,
                min_gap_sec=args.min_gap,
                custom_keywords=kws,
                use_asr=args.use_asr,
                batch_title=args.title,
                vision_mode=args.vision_mode,
                max_vision_frames=args.max_vision_frames,
            )
        elif args.cmd == "rerender":
            out = vault.rerender_note(args.id)
        elif args.cmd == "search":
            out = {"items": vault.search_notes(query=args.query, stage=args.stage)}
        elif args.cmd == "synthesize":
            nids = args.ids or [h["id"] for h in vault.search_notes(query=args.query, limit=20)]
            notes = [n for n in (vault.get_note(i) for i in nids) if n]
            if len(notes) < 2:
                print(json.dumps({"error": "至少需要 2 篇笔记"}, ensure_ascii=False), file=sys.stderr)
                sys.exit(1)
            out = vault.save_batch_synthesis(notes, batch_title=args.title)
        elif args.cmd == "cleanup":
            out = vault.cleanup_source_videos(args.ids, confirm_external=args.confirm_external)
        else:
            parser.print_help()
            sys.exit(2)
        print(json.dumps(out, ensure_ascii=False, indent=2))
    finally:
        vault.close()
