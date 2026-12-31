"""视界笔记 (Vision-Note) v1.1.0 纯标准库单元测试。"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from vision_note import __version__
from vision_note.asr import clean_transcript_segments, extract_screenshot_placeholders
from vision_note.attention import build_logic_diagram, refine_annotations, select_vision_inspect_indices
from vision_note.providers import normalize_logic_diagram, normalize_points
from vision_note.renderer import render_batch_synthesis, render_note_html, render_note_markdown
from vision_note.vault import VisionNoteVault


class TestVisionNoteV11(unittest.TestCase):
    def test_version_and_manifests(self):
        self.assertEqual(__version__, "1.1.0")
        plugin_json = json.loads((ROOT / "plugin.json").read_text(encoding="utf-8"))
        allowed_keys = {"name", "displayName", "version", "description", "logo", "suggestedPrompts"}
        self.assertTrue(set(plugin_json.keys()).issubset(allowed_keys))
        self.assertEqual(plugin_json["version"], "1.1.0")
        claude_plugin = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(claude_plugin["version"], "1.1.0")

    def test_clean_transcript_segments(self):
        raw = [
            {"start": 0.0, "end": 2.0, "text": "嗯，那个，今天我们学习正三角形"},
            {"start": 2.0, "end": 4.0, "text": "今天我们学习正三角形判断"},
            {"start": 4.2, "end": 6.0, "text": "呃，判断三边是否相等，对吧"},
            {"start": 6.2, "end": 8.0, "text": "if (a == b) { printf(\"yes\"); }"},
        ]
        cleaned, stats = clean_transcript_segments(raw)
        self.assertGreater(stats["textSavedPercent"], 0.0)
        self.assertLess(stats["cleanedChars"], stats["rawChars"])
        merged_text = " ".join(s["text"] for s in cleaned)
        self.assertIn("正三角形判断", merged_text)
        self.assertIn('if (a == b) { printf("yes"); }', merged_text)
        self.assertNotIn("对吧", merged_text)

    def test_extract_screenshot_placeholders(self):
        sample = "先看题干 *Screenshot-[00:12] 再看错误写法 [screenshot:05:54] 最后 [screenshot:01:02:03] 和 *Screenshot-[00:12]"
        self.assertEqual(extract_screenshot_placeholders(sample), [12.0, 354.0, 3723.0])

    def test_select_vision_inspect_indices(self):
        def _mk_frames():
            return [
                {"id": i + 1, "visualScore": s, "attentionScore": a}
                for i, (s, a) in enumerate(
                    [(0.9, 0.8), (0.1, 0.2), (0.2, 0.3), (0.95, 0.9), (0.15, 0.1), (0.3, 0.4), (0.85, 0.7), (0.2, 0.2)]
                )
            ]

        f_zero = _mk_frames()
        self.assertEqual(select_vision_inspect_indices(f_zero, "zero_vision", 3), [])
        self.assertFalse(any(f["inspectRecommended"] for f in f_zero))

        f_sel = _mk_frames()
        idx_sel = select_vision_inspect_indices(f_sel, "selective", 3)
        self.assertEqual(len(idx_sel), 3)
        self.assertEqual(sum(1 for f in f_sel if f["inspectRecommended"]), 3)
        self.assertIn(0, idx_sel)

        f_full = _mk_frames()
        self.assertEqual(select_vision_inspect_indices(f_full, "full", 3), list(range(8)))
        self.assertTrue(all(f["inspectRecommended"] for f in f_full))

    def test_render_chronological_and_conditional_mnemonic(self):
        with tempfile.TemporaryDirectory() as tmp:
            imgs = Path(tmp) / "images"
            imgs.mkdir()
            (imgs / "frame_01_00-10.jpg").write_bytes(b"\xff\xd8\xff\xe0test")
            (imgs / "frame_02_01-00.jpg").write_bytes(b"\xff\xd8\xff\xe0test")
            (imgs / "frame_03_02-00.jpg").write_bytes(b"\xff\xd8\xff\xe0test")

            frames = [
                {"timestampLabel": "00:10", "fileName": "frame_01_00-10.jpg", "stage": "concept", "enabled": True},
                {"timestampLabel": "01:00", "fileName": "frame_02_01-00.jpg", "stage": "practice", "enabled": True},
                {"timestampLabel": "02:00", "fileName": "frame_03_02-00.jpg", "stage": "summary", "enabled": True},
            ]
            # 故意打乱输入顺序，检查渲染严格按时间 1→2→3 推进且无口诀时不渲染口诀栏
            points_no_mnem = normalize_points(
                [
                    {
                        "frameIndex": 2,
                        "timestamp": "02:00",
                        "stage": "summary",
                        "title": "总结嵌套逻辑",
                        "frameSummary": "末尾总结双层 if 等效 AND",
                        "keyPoints": ["条件过多时嵌套变深"],
                        "mnemonic": "无",
                    },
                    {
                        "frameIndex": 0,
                        "timestamp": "00:10",
                        "stage": "concept",
                        "title": "读懂题干约束",
                        "frameSummary": "展示整数三边输入要求",
                        "keyPoints": ["输入为整数用 %d"],
                        "mnemonic": "",
                    },
                    {
                        "frameIndex": 1,
                        "timestamp": "01:00",
                        "stage": "practice",
                        "title": "连等陷阱",
                        "frameSummary": '演示 if (a = b = c) 与 "<>&" 转义',
                        "keyPoints": ["C 语言不支持链式比较"],
                        "contextBridge": "先排错再给正解",
                    },
                ],
                frames,
            )
            note = {
                "id": "vn_test_01",
                "title": "正三角形判断测试",
                "pattern": "lecture",
                "visionMode": "selective",
                "frames": frames,
                "attentionPoints": points_no_mnem,
                "executiveSummary": "用双层嵌套 if 判断正三角形。",
                "coreTakeaways": ["先测边界", "避开连等陷阱"],
                "mnemonics": ["暂无"],
                "keywords": ["C语言", "嵌套if"],
                "tokenSavings": {"tokenSavedPercent": 98.5, "textSavedPercent": 24.0},
            }
            md = render_note_markdown(note)
            html_doc = render_note_html(note, imgs)

            body = md[md.index("## 一、连贯图文精读") :]
            self.assertLess(body.index("读懂题干约束"), body.index("连等陷阱"))
            self.assertLess(body.index("连等陷阱"), body.index("总结嵌套逻辑"))
            self.assertNotIn("隐蔽", md)
            self.assertNotIn("易忽略细节", md)
            self.assertNotIn("口诀", md)
            self.assertIn("```mermaid", md)
            self.assertIn("flowchart TD", md)
            self.assertNotIn("口诀", html_doc)
            self.assertIn("<svg", html_doc)
            self.assertIn("&lt;&gt;&amp;", html_doc)

            # 加入真实口诀后应正确渲染口诀栏
            note["mnemonics"] = ["单等赋值双等判，嵌套两关才过关"]
            note["attentionPoints"][1]["mnemonic"] = "单等赋值双等判"
            md_with_mnem = render_note_markdown(note)
            html_with_mnem = render_note_html(note, imgs)
            self.assertIn("二、记忆口诀", md_with_mnem)
            self.assertIn("单等赋值双等判", md_with_mnem)
            self.assertIn("二、记忆口诀", html_with_mnem)

    def test_legacy_v10_compatibility_and_synthesis(self):
        with tempfile.TemporaryDirectory() as tmp:
            imgs = Path(tmp) / "images"
            imgs.mkdir()
            (imgs / "frame_01_00-12.jpg").write_bytes(b"\xff\xd8\xff\xe0test")
            legacy = {
                "id": "vn_legacy",
                "title": "旧版 v1.0 笔记",
                "pattern": "general",
                "frames": [{"timestampLabel": "00:12", "fileName": "frame_01_00-12.jpg", "stage": "concept", "enabled": True}],
                "attentionPoints": [
                    {
                        "id": 1,
                        "frameIndex": 0,
                        "timestamp": "00:12",
                        "kind": "problem",
                        "stage": "concept",
                        "bbox": [0.1, 0.2, 0.8, 0.5],
                        "title": "题干说明",
                        "boardText": "旧版板书内容",
                        "drawnMark": "隐蔽细节：注意整数输入",
                        "speechNote": "口述说明",
                        "summary": "旧版摘要",
                        "enabled": True,
                    }
                ],
                "keywords": ["C语言"],
                "tokenSavings": {"tokenSavedPercent": 98.8},
            }
            md = render_note_markdown(legacy)
            self.assertIn("**截图内容**：旧版板书内容", md)
            self.assertIn("注意整数输入", md)
            self.assertNotIn("隐蔽细节", md)
            self.assertIn("```mermaid", md)

            syn_md, syn_html = render_batch_synthesis([legacy, {**legacy, "id": "vn_2", "title": "第二篇笔记"}])
            self.assertIn("```mermaid", syn_md)
            self.assertIn("<svg", syn_html)

    def test_vault_crud_and_mcp_stdio(self):
        with tempfile.TemporaryDirectory() as tmp:
            vault = VisionNoteVault(Path(tmp) / "vault")
            try:
                fake_video = vault.sources_dir / "demo.mp4"
                fake_video.write_bytes(b"fake-video-content" * 20)
                ndir = vault.allocate_note_dir("测试课程", "vn_unit01")
                (ndir / "images" / "frame_01_00-05.jpg").write_bytes(b"\xff\xd8\xff\xe0img")
                frames = [{"id": 1, "timestampLabel": "00:05", "fileName": "frame_01_00-05.jpg", "stage": "concept", "enabled": True}]
                refined = refine_annotations([], frames, [{"start": 0.0, "end": 5.0, "text": "核心概念说明"}], {"keywords": ["测试"], "coreTakeaways": ["要点A"]}, title="测试课程")
                saved = vault.save_note(
                    {
                        "id": "vn_unit01",
                        "title": "测试课程",
                        "sourceVideoPath": str(fake_video),
                        "sourceVideoManaged": True,
                        "frames": frames,
                        **refined,
                        "tokenSavings": {"tokenSavedPercent": 99.0},
                    },
                    note_dir=ndir,
                )
                self.assertTrue(Path(saved["noteMarkdownPath"]).is_file())
                self.assertTrue(Path(saved["noteHtmlPath"]).is_file())
                updated = vault.commit_annotations(
                    "vn_unit01",
                    saved["attentionPoints"],
                    executive_summary="更新后的主旨",
                    narrative_flow=["[00:05] 开篇说明"],
                    mnemonics=["无", ""],
                    logic_diagram=normalize_logic_diagram(None, saved["attentionPoints"], "测试课程"),
                )
                self.assertEqual(updated["mnemonics"], [])
                self.assertEqual(len(vault.search_notes("测试")), 1)
                rerendered = vault.rerender_note("vn_unit01")
                self.assertIn("更新后的主旨", Path(rerendered["noteMarkdownPath"]).read_text(encoding="utf-8"))
                cleaned = vault.cleanup_source_videos(["vn_unit01"])
                self.assertGreater(cleaned["totalFreedBytes"], 0)
                self.assertFalse(fake_video.exists())
                self.assertTrue(Path(saved["noteMarkdownPath"]).is_file())
            finally:
                vault.close()

        # 验证 stdio MCP 握手与工具列表（隔离到临时 Vault 目录）
        import os

        with tempfile.TemporaryDirectory() as mcp_tmp:
            env = {**os.environ, "VISION_NOTE_VAULT_DIR": mcp_tmp}
            requests = [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
                {"jsonrpc": "2.0", "id": 3, "method": "prompts/list", "params": {}},
                {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "vision_note_status", "arguments": {}}},
            ]
            stdin_payload = "\n".join(json.dumps(r) for r in requests) + "\n"
            proc = subprocess.run(
                [sys.executable, str(ROOT / "vision_note" / "mcp_server.py"), "--transport", "stdio"],
                input=stdin_payload,
                capture_output=True,
                text=True,
                encoding="utf-8",
                env=env,
                timeout=20,
                check=True,
            )
        replies = [json.loads(line) for line in proc.stdout.strip().splitlines() if line.strip()]
        self.assertEqual(len(replies), 4)
        self.assertEqual(replies[0]["result"]["serverInfo"]["version"], "1.1.0")
        self.assertEqual(len(replies[1]["result"]["tools"]), 8)
        self.assertEqual(len(replies[2]["result"]["prompts"]), 3)
        status_data = json.loads(replies[3]["result"]["content"][0]["text"])
        self.assertEqual(status_data["version"], "1.1.0")
        self.assertIn("visionMode", status_data)

    def test_multipin_small_boxes_and_giant_box_suppression(self):
        self.assertFalse((ROOT / "docs" / "INTRO_TEMPLATES.md").exists())
        readme_text = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertNotIn("INTRO_TEMPLATES", readme_text)

        with tempfile.TemporaryDirectory() as tmp:
            imgs = Path(tmp) / "images"
            imgs.mkdir()
            (imgs / "frame_01_01-50.jpg").write_bytes(b"\xff\xd8\xff\xe0test")
            (imgs / "frame_02_02-54.jpg").write_bytes(b"\xff\xd8\xff\xe0test")
            (imgs / "frame_03_04-50.jpg").write_bytes(b"\xff\xd8\xff\xe0test")
            frames = [
                {"timestampLabel": "01:50", "fileName": "frame_01_01-50.jpg", "stage": "concept", "enabled": True},
                {"timestampLabel": "02:54", "fileName": "frame_02_02-54.jpg", "stage": "concept", "enabled": True},
                {"timestampLabel": "04:50", "fileName": "frame_03_04-50.jpg", "stage": "practice", "enabled": True},
            ]
            pts = normalize_points(
                [
                    {
                        "frameIndex": 0,
                        "timestamp": "01:50",
                        "stage": "concept",
                        "title": "价格与均线栏",
                        "bbox": [0.34, 0.03, 0.56, 0.13],
                        "frameSummary": "ETH 30m 图表",
                        "frameTakeaway": "放量突破 MA60 启动",
                        "keyPoints": ["现价 2,427.71"],
                    },
                    {
                        "frameIndex": 0,
                        "timestamp": "01:50",
                        "stage": "concept",
                        "title": "MACD 金叉放大",
                        "bbox": [0.85, 0.68, 0.93, 0.90],
                        "keyPoints": ["红柱上穿零轴"],
                    },
                    {
                        "frameIndex": 1,
                        "timestamp": "02:54",
                        "stage": "concept",
                        "title": "参考帧无框",
                        "bbox": None,
                        "keyPoints": ["未看图仅保留文字"],
                    },
                    {
                        "frameIndex": 2,
                        "timestamp": "04:50",
                        "stage": "practice",
                        "title": "过大框应抑制",
                        "bbox": [0.02, 0.02, 0.98, 0.98],
                        "keyPoints": ["面积超过 62% 不应画整屏大框"],
                    },
                ],
                frames,
            )
            note = {
                "id": "vn_multipin",
                "title": "多小框测试",
                "pattern": "trading",
                "frames": frames,
                "attentionPoints": pts,
                "executiveSummary": "测试同帧多小框与旁侧小结。",
                "coreTakeaways": ["小框精确定位"],
            }
            md = render_note_markdown(note)
            html_doc = render_note_html(note, imgs)

            # 同帧图片只渲染一次，且含 ① ② 编号与本帧小结
            self.assertEqual(md.count("images/frame_01_01-50.jpg"), 1)
            self.assertIn("① 价格与均线栏", md)
            self.assertIn("② MACD 金叉放大", md)
            self.assertIn("**本帧小结**：放量突破 MA60 启动", md)

            # HTML 含并排布局、刚好 2 个小框（None 与整屏大框均被抑制）
            self.assertIn('class="frame-grid"', html_doc)
            self.assertEqual(html_doc.count('class="pin"'), 2)
            self.assertEqual(html_doc.count('class="callout-item"'), 2)
            self.assertIn('class="mini-sum"', html_doc)


if __name__ == "__main__":
    unittest.main()
