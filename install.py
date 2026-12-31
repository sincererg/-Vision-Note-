"""视界笔记 (Vision-Note) 跨平台 AI 智能体安装与配置生成器（纯 Python 3 标准库）。"""

import argparse
import json
import shutil
import sys
import zipfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def _ignore(_dir, contents):
    ignored = set()
    for name in contents:
        if name in {"__pycache__", ".git", ".env", "vault", "downloads", "dist", "tmp", "temp", "tests"}:
            ignored.add(name)
        elif name.endswith((".pyc", ".pyo", ".mp4", ".mov", ".mkv", ".webm", ".log", ".zip")):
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


def install_workbuddy() -> Path:
    dst = Path.home() / ".workbuddy" / "skills" / "vision-note"
    dst.mkdir(parents=True, exist_ok=True)
    shutil.copy2(BASE_DIR / "skills" / "vision-note" / "SKILL.md", dst / "SKILL.md")
    shutil.copytree(BASE_DIR / "vision_note", dst / "vision_note", ignore=_ignore, dirs_exist_ok=True)
    py_exe = sys.executable.replace("\\", "/")
    mcp_script = (BASE_DIR / "vision_note" / "mcp_server.py").resolve().as_posix()
    cfg = {"mcpServers": {"vision-note": {"type": "stdio", "command": py_exe, "args": [mcp_script]}}}
    print(f"[OK] 已安装到腾讯 WorkBuddy Skill 目录：{dst}")
    print("请将以下内容合并到 %USERPROFILE%\\.workbuddy\\mcp.json（或 ~/.workbuddy/mcp.json），然后在客户端点击启用/信任：\n")
    print(json.dumps(cfg, ensure_ascii=False, indent=2))
    return dst


def format_dsh_patch_yaml(py_exe: str, mcp_script: str) -> str:
    return "\n".join(
        [
            "# 视界笔记 (Vision-Note) DeepSeek Harness (dsh) cordis.patch.yml 片段",
            "# 追加到 ~/.dsh/profiles/web/cordis.patch.yml（或其他 profile 目录）即可挂载",
            "- insert:",
            "    - id: mcp-vision-note",
            "      name: '@deepseek-ai/dsh-mcp-client'",
            "      config:",
            "        serverName: vision-note",
            "        transport: stdio",
            f"        command: '{py_exe}'",
            "        args:",
            f"          - '{mcp_script}'",
            "        # 可选：自定义 Vault 目录或视觉模式",
            "        # env:",
            "        #   VISION_NOTE_VISION_MODE: selective",
            "        #   VISION_NOTE_MAX_VISION_FRAMES: '3'",
            "        #   VISION_NOTE_VAULT_DIR: !!js process.env.VISION_NOTE_VAULT_DIR",
            "",
            "# 远程/HTTP 模式示例（先启动: python vision_note/mcp_server.py --transport http --host 127.0.0.1 --port 8766）",
            "# - insert:",
            "#     - id: mcp-vision-note-http",
            "#       name: '@deepseek-ai/dsh-mcp-client'",
            "#       config:",
            "#         serverName: vision-note",
            "#         transport: streamable-http",
            "#         url: http://127.0.0.1:8766/mcp",
            "#         # headers:",
            "#         #   Authorization: !!js '`Bearer ${process.env.MCP_TOKEN}`'",
        ]
    )


def install_dsh() -> Path:
    py_exe = sys.executable.replace("\\", "/")
    mcp_script = (BASE_DIR / "vision_note" / "mcp_server.py").resolve().as_posix()
    yaml_text = format_dsh_patch_yaml(py_exe, mcp_script)
    out_dir = BASE_DIR / "dist"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "vision-note-dsh.cordis.patch.yml"
    out_path.write_text(yaml_text + "\n", encoding="utf-8")
    print(f"[OK] 已生成 DeepSeek Harness 配置片段：{out_path}")
    print("请将其内容追加到 ~/.dsh/profiles/web/cordis.patch.yml，或在 Web UI Settings -> MCP 中填入对应参数：\n")
    print(yaml_text)
    return out_path


def build_doubao_zip() -> Path:
    skill_md = BASE_DIR / "skills" / "vision-note" / "SKILL.md"
    pkg_dir = BASE_DIR / "vision_note"
    if not skill_md.is_file():
        raise FileNotFoundError(f"未找到技能说明文件：{skill_md}")
    if not pkg_dir.is_dir():
        raise FileNotFoundError(f"未找到核心代码目录：{pkg_dir}")

    out_dir = BASE_DIR / "dist"
    out_dir.mkdir(parents=True, exist_ok=True)
    zip_path = out_dir / "vision-note-doubao-skill.zip"

    ignored_dirs = {"__pycache__", ".git", "vault", "downloads", "dist", "tmp", "temp", "tests"}
    ignored_exts = (".pyc", ".pyo", ".mp4", ".mov", ".mkv", ".webm", ".log", ".zip")

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        # 豆包工作模式要求 SKILL.md 位于压缩包根目录
        zf.write(skill_md, arcname="SKILL.md")
        for file_path in sorted(pkg_dir.rglob("*")):
            if not file_path.is_file():
                continue
            rel = file_path.relative_to(BASE_DIR)
            if any(part in ignored_dirs for part in rel.parts):
                continue
            if file_path.name == ".env" or file_path.name.endswith(ignored_exts):
                continue
            zf.write(file_path, arcname=rel.as_posix())

    print(f"[OK] 已打包豆包工作模式 Skill：{zip_path}（{zip_path.stat().st_size} bytes）")
    print("请在豆包「插件·技能·伙伴 -> 我的技能 -> 新建 -> 上传技能」中导入此 .zip。")
    return zip_path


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
    print("\n[4] DeepSeek Harness (dsh)（~/.dsh/profiles/web/cordis.patch.yml）")
    print(format_dsh_patch_yaml(py_exe, mcp_script))
    print("\n[5] 豆包工作模式（Doubao Work）")
    print("打包 Skill: python install.py --build-doubao-zip")
    print(f'启动 HTTP MCP: "{py_exe}" "{mcp_script}" --transport http --host 127.0.0.1 --port 8766')
    print("\n[6] 腾讯 WorkBuddy（~/.workbuddy/mcp.json）")
    print(json.dumps({"mcpServers": {"vision-note": {"type": "stdio", "command": py_exe, "args": [mcp_script]}}}, ensure_ascii=False, indent=2))
    print("\n[7] ChatGPT Connectors / 远程 HTTP MCP")
    print(f'"{py_exe}" "{mcp_script}" --transport http --host 127.0.0.1 --port 8766')
    print("=" * 64)


def main() -> None:
    parser = argparse.ArgumentParser(description="视界笔记 (Vision-Note) 安装与配置生成器")
    parser.add_argument("--target", choices=["antigravity", "codex", "dsh", "workbuddy"], default=None)
    parser.add_argument("--build-doubao-zip", action="store_true", help="打包豆包工作模式 Skill .zip 到 dist/")
    parser.add_argument("--print-config", action="store_true")
    args = parser.parse_args()
    if args.target == "antigravity":
        install_antigravity()
    elif args.target == "codex":
        install_codex()
    elif args.target == "dsh":
        install_dsh()
    elif args.target == "workbuddy":
        install_workbuddy()
    if args.build_doubao_zip:
        build_doubao_zip()
    if args.print_config or (args.target is None and not args.build_doubao_zip):
        print_configs()


if __name__ == "__main__":
    main()
