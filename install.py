"""视界笔记 (Vision-Note) 跨平台 AI 智能体安装与配置生成器（纯 Python 3 标准库）。"""

import argparse
import json
import shutil
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def _ignore(_dir, contents):
    ignored = set()
    for name in contents:
        if name in {"__pycache__", ".git", ".env", "vault", "downloads", "tmp", "temp", "tests"}:
            ignored.add(name)
        elif name.endswith((".pyc", ".pyo", ".mp4", ".mov", ".mkv", ".webm", ".log")):
            ignored.add(name)
    return ignored


def install_antigravity() -> Path:
    dst = Path.home() / ".gemini" / "config" / "plugins" / "vision-note"
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(BASE_DIR, dst, ignore=_ignore, dirs_exist_ok=True)
    print(f"[OK] 已安装到 Antigravity 插件目录：{dst}")
    return dst


def install_codex() -> Path:
    dst = Path.home() / ".codex" / "skills" / "vision-note"
    dst.mkdir(parents=True, exist_ok=True)
    shutil.copy2(BASE_DIR / "skills" / "vision-note" / "SKILL.md", dst / "SKILL.md")
    shutil.copytree(BASE_DIR / "vision_note", dst / "vision_note", ignore=_ignore, dirs_exist_ok=True)
    print(f"[OK] 已安装到 OpenAI Codex Skill 目录：{dst}")
    return dst


def print_configs() -> None:
    py_exe = sys.executable.replace("\\", "/")
    mcp_script = (BASE_DIR / "vision_note" / "mcp_server.py").resolve().as_posix()
    cfg = {"mcpServers": {"vision-note": {"command": py_exe, "args": [mcp_script]}}}
    print("=" * 64)
    print("  视界笔记 (Vision-Note) 全平台 AI 智能体无界面接入配置")
    print("=" * 64)
    print("\n[1] Claude Code")
    print(f'claude mcp add vision-note -- "{py_exe}" "{mcp_script}"')
    print("\n[2] Claude Desktop / Cursor / Windsurf / Cline")
    print(json.dumps(cfg, ensure_ascii=False, indent=2))
    print("\n[3] OpenAI Codex CLI（~/.codex/config.toml）")
    print("[mcp_servers.vision-note]")
    print(f'command = "{py_exe}"')
    print(f'args = ["{mcp_script}"]')
    print("\n[4] ChatGPT Connectors / 远程 HTTP MCP")
    print(f'"{py_exe}" "{mcp_script}" --transport http --host 127.0.0.1 --port 8766')
    print("=" * 64)


def main() -> None:
    parser = argparse.ArgumentParser(description="视界笔记 (Vision-Note) 安装与配置生成器")
    parser.add_argument("--target", choices=["antigravity", "codex"], default=None)
    parser.add_argument("--print-config", action="store_true")
    args = parser.parse_args()
    if args.target == "antigravity":
        install_antigravity()
    elif args.target == "codex":
        install_codex()
    if args.print_config or args.target is None:
        print_configs()


if __name__ == "__main__":
    main()
