"""视界笔记 Obsidian 风格本地归档库 + SQLite 关键词索引 + 阅后安全清理。

目录结构（VISION_NOTE_VAULT_DIR 可自定义，默认 ~/.vision-note/vault）：
vault/
├── index.db                               # SQLite（notes + keyword_index）
├── sources/                               # 托管下载的原视频（阅后可一键删除）
├── notes/<YYYY-MM-DD>_<slug>/
│   ├── note.md                            # Obsidian 兼容 Markdown（YAML + [[双链]] + 原图引用）
│   ├── document.html                      # 单文件带目录图文 HTML（内嵌真实原图）
│   ├── meta.json                          # 完整结构化元数据
│   └── images/frame_XX_MM-SS.jpg          # 高清真实原画面截图
└── batches/<YYYY-MM-DD>_batch_<id>/
    ├── synthesis.md                       # 跨视频统一规律总文档
    ├── synthesis.html                     # 带目录总文档 HTML
    └── manifest.json
"""

import json
import os
import re
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from .attention import _clean_mnemonic_text, build_logic_diagram, build_narrative_flow
from .providers import normalize_logic_diagram
from .renderer import render_batch_synthesis, render_note_html, render_note_markdown

DEFAULT_VAULT_DIR = Path.home() / ".vision-note" / "vault"
ALLOWED_STAGES = {"concept", "practice", "summary"}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _slugify(text: str) -> str:
    s = re.sub(r"[^\w\u4e00-\u9fff-]+", "_", str(text or "note")).strip("_")
    return (s[:28] or "note")


class VisionNoteVault:
    def __init__(self, vault_dir: Optional[Path] = None) -> None:
        env = os.getenv("VISION_NOTE_VAULT_DIR", "").strip()
        self.root = Path(vault_dir or env or DEFAULT_VAULT_DIR).expanduser().resolve()
        self.notes_dir = self.root / "notes"
        self.batches_dir = self.root / "batches"
        self.sources_dir = self.root / "sources"
        self.db_path = self.root / "index.db"
        for d in (self.root, self.notes_dir, self.batches_dir, self.sources_dir):
            d.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS notes (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    pattern TEXT DEFAULT 'general',
                    note_dir TEXT NOT NULL,
                    source_url TEXT DEFAULT '',
                    source_video_path TEXT DEFAULT '',
                    source_video_managed INTEGER DEFAULT 0,
                    source_video_size_bytes INTEGER DEFAULT 0,
                    source_video_deleted INTEGER DEFAULT 0,
                    token_saved_percent REAL DEFAULT 0,
                    keywords_json TEXT DEFAULT '[]',
                    arc_counts_json TEXT DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    meta_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS keyword_index (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    note_id TEXT NOT NULL,
                    keyword TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    point_id INTEGER,
                    timestamp TEXT DEFAULT '',
                    snippet TEXT DEFAULT ''
                );
                CREATE INDEX IF NOT EXISTS idx_vn_kw ON keyword_index(keyword);
                CREATE INDEX IF NOT EXISTS idx_vn_note ON keyword_index(note_id);
                CREATE INDEX IF NOT EXISTS idx_vn_stage ON keyword_index(stage);
                """
            )
            self._conn.commit()

    def allocate_note_dir(self, title: str, note_id: str) -> Path:
        folder = self.notes_dir / f"{_today()}_{_slugify(title)}_{note_id[-6:]}"
        (folder / "images").mkdir(parents=True, exist_ok=True)
        return folder

    def _rebuild_index(self, note_id: str, title: str, keywords: List[str], points: List[Dict[str, Any]]) -> None:
        self._conn.execute("DELETE FROM keyword_index WHERE note_id = ?", (note_id,))
        rows = []
        seen = set()
        for kw in keywords:
            k = str(kw).strip()
            if k and (k.lower(), "summary", None) not in seen:
                seen.add((k.lower(), "summary", None))
                rows.append((note_id, k, "summary", None, "", title[:80]))
        for p in points:
            st = str(p.get("stage") or "practice")
            if st not in ALLOWED_STAGES:
                st = "practice"
            pid = p.get("id")
            ts = str(p.get("timestamp") or "")
            snippet = str(p.get("title") or p.get("speechNote") or "")[:90]
            for kw in [*(p.get("keywords") or []), p.get("title", "")]:
                k = str(kw).strip()
                if not k:
                    continue
                sig = (k.lower(), st, pid)
                if sig in seen:
                    continue
                seen.add(sig)
                rows.append((note_id, k, st, pid, ts, snippet))
        if rows:
            self._conn.executemany(
                "INSERT INTO keyword_index (note_id, keyword, stage, point_id, timestamp, snippet) VALUES (?, ?, ?, ?, ?, ?)",
                rows,
            )

    def find_related_notes(self, note_id: str, keywords: List[str], limit: int = 4) -> List[Dict[str, str]]:
        if not keywords:
            return []
        kw_set = {k.lower() for k in keywords if k}
        related: List[Dict[str, Any]] = []
        with self._lock:
            rows = self._conn.execute("SELECT id, title, keywords_json FROM notes WHERE id != ?", (note_id,)).fetchall()
        for r in rows:
            other_kws = json.loads(r["keywords_json"] or "[]")
            shared = [k for k in other_kws if k.lower() in kw_set]
            if shared:
                related.append({"id": r["id"], "title": r["title"], "shared": "、".join(shared[:4]), "score": len(shared)})
        related.sort(key=lambda x: x["score"], reverse=True)
        return [{k: v for k, v in x.items() if k != "score"} for x in related[:limit]]

    def _write_rendered_files(self, note: Dict[str, Any], note_dir: Path) -> Dict[str, str]:
        related = self.find_related_notes(note["id"], list(note.get("keywords") or []))
        images_dir = note_dir / "images"
        md_text = render_note_markdown(note, related_links=related)
        html_text = render_note_html(note, images_dir=images_dir, related_links=related)
        md_path = note_dir / "note.md"
        html_path = note_dir / "document.html"
        meta_path = note_dir / "meta.json"
        md_path.write_text(md_text, encoding="utf-8")
        html_path.write_text(html_text, encoding="utf-8")
        meta_path.write_text(json.dumps(note, ensure_ascii=False, indent=2), encoding="utf-8")
        return {
            "noteDir": str(note_dir),
            "noteMarkdownPath": str(md_path),
            "noteHtmlPath": str(html_path),
            "metaPath": str(meta_path),
            "imagesDir": str(images_dir),
        }

    def save_note(self, note_data: Dict[str, Any], note_dir: Path) -> Dict[str, Any]:
        note_id = str(note_data.get("id") or f"vn_{uuid.uuid4().hex[:10]}")
        now = _now_iso()
        video_path = str(note_data.get("sourceVideoPath") or "").strip()
        size_bytes = Path(video_path).stat().st_size if (video_path and Path(video_path).is_file()) else 0
        sav = note_data.get("tokenSavings") or {}
        saved_pct = float(sav.get("tokenSavedPercent") or note_data.get("tokenSavedPercent") or 0.0)
        keywords = [str(k).strip() for k in (note_data.get("keywords") or []) if str(k).strip()]
        points = list(note_data.get("attentionPoints") or [])
        arc_counts = note_data.get("arcCounts") or {"concept": 0, "practice": 0, "summary": 0}

        note = {
            **note_data,
            "id": note_id,
            "createdAt": note_data.get("createdAt") or now,
            "updatedAt": now,
            "noteDir": str(note_dir),
            "sourceVideoSizeBytes": size_bytes,
            "sourceVideoRetained": bool(video_path and Path(video_path).is_file()),
            "sourceVideoDeleted": False,
            "tokenSavedPercent": saved_pct,
        }
        paths = self._write_rendered_files(note, note_dir)
        note.update(paths)

        with self._lock:
            self._conn.execute(
                """
                INSERT INTO notes (
                    id, title, pattern, note_dir, source_url, source_video_path,
                    source_video_managed, source_video_size_bytes, source_video_deleted,
                    token_saved_percent, keywords_json, arc_counts_json,
                    created_at, updated_at, meta_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    title=excluded.title, pattern=excluded.pattern, note_dir=excluded.note_dir,
                    source_url=excluded.source_url, source_video_path=excluded.source_video_path,
                    source_video_managed=excluded.source_video_managed,
                    source_video_size_bytes=excluded.source_video_size_bytes,
                    token_saved_percent=excluded.token_saved_percent,
                    keywords_json=excluded.keywords_json, arc_counts_json=excluded.arc_counts_json,
                    updated_at=excluded.updated_at, meta_json=excluded.meta_json
                """,
                (
                    note_id,
                    str(note["title"]),
                    str(note.get("pattern") or "general"),
                    str(note_dir),
                    str(note.get("sourceUrl") or ""),
                    video_path,
                    1 if note.get("sourceVideoManaged") else 0,
                    size_bytes,
                    saved_pct,
                    json.dumps(keywords, ensure_ascii=False),
                    json.dumps(arc_counts, ensure_ascii=False),
                    note["createdAt"],
                    now,
                    json.dumps(note, ensure_ascii=False),
                ),
            )
            self._rebuild_index(note_id, str(note["title"]), keywords, points)
            self._conn.commit()
        return note

    def get_note(self, note_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            row = self._conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
            if not row:
                return None
            meta = json.loads(row["meta_json"])
            vp = str(row["source_video_path"] or "")
            deleted = bool(row["source_video_deleted"])
            meta["sourceVideoDeleted"] = deleted
            meta["sourceVideoRetained"] = bool(vp and not deleted and Path(vp).is_file())
            meta["sourceVideoPath"] = vp if meta["sourceVideoRetained"] else ""
            return meta

    def commit_annotations(
        self,
        note_id: str,
        attention_points: List[Dict[str, Any]],
        title: Optional[str] = None,
        keywords: Optional[List[str]] = None,
        core_takeaways: Optional[List[str]] = None,
        executive_summary: Optional[str] = None,
        narrative_flow: Optional[List[str]] = None,
        mnemonics: Optional[List[str]] = None,
        logic_diagram: Optional[Any] = None,
    ) -> Dict[str, Any]:
        note = self.get_note(note_id)
        if not note:
            raise FileNotFoundError(f"未找到笔记：{note_id}")
        if title is not None:
            note["title"] = str(title).strip() or note["title"]
        note["attentionPoints"] = attention_points
        if keywords is not None:
            note["keywords"] = [str(k).strip() for k in keywords if str(k).strip()]
        if core_takeaways is not None:
            note["coreTakeaways"] = list(core_takeaways)
        if executive_summary is not None:
            note["executiveSummary"] = str(executive_summary).strip()
        if narrative_flow is not None:
            clean_flow = [str(x).strip() for x in narrative_flow if str(x).strip()]
            note["narrativeFlow"] = clean_flow if clean_flow else build_narrative_flow(attention_points)
        elif not note.get("narrativeFlow"):
            note["narrativeFlow"] = build_narrative_flow(attention_points)
        if mnemonics is not None:
            cleaned_mn = [_clean_mnemonic_text(m) for m in mnemonics]
            note["mnemonics"] = [m for m in cleaned_mn if m]
        if logic_diagram is not None:
            note["logicDiagram"] = normalize_logic_diagram(logic_diagram, attention_points, title=note["title"])
        else:
            note["logicDiagram"] = build_logic_diagram(attention_points, title=note["title"])

        arc = {"concept": 0, "practice": 0, "summary": 0}
        for p in attention_points:
            if p.get("enabled", True) is not False:
                st = str(p.get("stage") or "practice")
                arc[st if st in ALLOWED_STAGES else "practice"] += 1
        note["arcCounts"] = arc
        note["needsAgentInspection"] = False
        note["updatedAt"] = _now_iso()

        note_dir = Path(note["noteDir"])
        self._write_rendered_files(note, note_dir)
        with self._lock:
            self._conn.execute(
                "UPDATE notes SET title=?, keywords_json=?, arc_counts_json=?, updated_at=?, meta_json=? WHERE id=?",
                (
                    note["title"],
                    json.dumps(note.get("keywords") or [], ensure_ascii=False),
                    json.dumps(arc, ensure_ascii=False),
                    note["updatedAt"],
                    json.dumps(note, ensure_ascii=False),
                    note_id,
                ),
            )
            self._rebuild_index(note_id, note["title"], list(note.get("keywords") or []), attention_points)
            self._conn.commit()
        return note

    def rerender_note(self, note_id: str) -> Dict[str, Any]:
        """使用最新渲染模板重渲已归档笔记，不改动原视频或原图。"""
        note = self.get_note(note_id)
        if not note:
            raise FileNotFoundError(f"未找到笔记：{note_id}")
        note_dir = Path(note["noteDir"])
        paths = self._write_rendered_files(note, note_dir)
        note.update(paths)
        return note

    def search_notes(self, query: str = "", stage: str = "", limit: int = 30) -> List[Dict[str, Any]]:
        q = str(query or "").strip()
        st = str(stage or "").strip().lower()
        if st not in ALLOWED_STAGES:
            st = ""
        with self._lock:
            if not q and not st:
                rows = self._conn.execute("SELECT * FROM notes ORDER BY updated_at DESC LIMIT ?", (max(1, limit),)).fetchall()
            else:
                like = f"%{q}%"
                sql = (
                    "SELECT DISTINCT n.*, COALESCE(k.hits, 0) AS hits FROM notes n "
                    "LEFT JOIN (SELECT note_id, COUNT(*) AS hits FROM keyword_index "
                    "WHERE (?='' OR keyword LIKE ? OR snippet LIKE ?) AND (?='' OR stage=?) GROUP BY note_id) k "
                    "ON n.id = k.note_id "
                    "WHERE ((?='' OR n.title LIKE ? OR n.keywords_json LIKE ? OR n.meta_json LIKE ? OR k.hits > 0) "
                    "AND (?='' OR k.hits > 0)) ORDER BY hits DESC, n.updated_at DESC LIMIT ?"
                )
                rows = self._conn.execute(sql, (q, like, like, st, st, q, like, like, like, st, max(1, limit))).fetchall()
            out = []
            for r in rows:
                meta = json.loads(r["meta_json"])
                out.append(
                    {
                        "id": r["id"],
                        "title": r["title"],
                        "pattern": r["pattern"],
                        "keywords": json.loads(r["keywords_json"] or "[]"),
                        "arcCounts": json.loads(r["arc_counts_json"] or "{}"),
                        "tokenSavedPercent": float(r["token_saved_percent"] or 0),
                        "noteMarkdownPath": meta.get("noteMarkdownPath", ""),
                        "noteHtmlPath": meta.get("noteHtmlPath", ""),
                        "sourceVideoRetained": bool(r["source_video_path"] and not r["source_video_deleted"] and Path(r["source_video_path"]).is_file()),
                        "updatedAt": r["updated_at"],
                    }
                )
            return out

    def save_batch_synthesis(self, notes: List[Dict[str, Any]], batch_title: str = "") -> Dict[str, str]:
        batch_id = f"{_today()}_batch_{uuid.uuid4().hex[:6]}"
        bdir = self.batches_dir / batch_id
        bdir.mkdir(parents=True, exist_ok=True)
        md, html_doc = render_batch_synthesis(notes, batch_title=batch_title)
        md_p = bdir / "synthesis.md"
        html_p = bdir / "synthesis.html"
        mf_p = bdir / "manifest.json"
        md_p.write_text(md, encoding="utf-8")
        html_p.write_text(html_doc, encoding="utf-8")
        mf_p.write_text(
            json.dumps({"batchId": batch_id, "noteIds": [n["id"] for n in notes], "createdAt": _now_iso()}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return {
            "batchId": batch_id,
            "batchDir": str(bdir),
            "synthesisMarkdownPath": str(md_p),
            "synthesisHtmlPath": str(html_p),
        }

    def cleanup_source_videos(self, note_ids: List[str], confirm_external: bool = False) -> Dict[str, Any]:
        """阅后安全删除原视频源文件，完整保留高清原图、Markdown 与图文 HTML。"""
        results = []
        total_freed = 0
        for nid in note_ids:
            with self._lock:
                row = self._conn.execute("SELECT source_video_path, source_video_deleted FROM notes WHERE id=?", (nid,)).fetchone()
            if not row:
                results.append({"noteId": nid, "deleted": False, "reason": "未找到笔记"})
                continue
            vp = str(row["source_video_path"] or "").strip()
            if not vp or not Path(vp).is_file():
                results.append({"noteId": nid, "deleted": False, "reason": "无保留原视频"})
                continue
            target = Path(vp).resolve()
            is_managed = str(target).startswith(str(self.sources_dir.resolve()))
            if not is_managed and not confirm_external:
                results.append({"noteId": nid, "deleted": False, "reason": "位于托管目录外，需传 confirmExternal=true 确认删除"})
                continue
            sz = target.stat().st_size
            target.unlink()
            total_freed += sz
            with self._lock:
                self._conn.execute(
                    "UPDATE notes SET source_video_path='', source_video_deleted=1, updated_at=? WHERE id=?",
                    (_now_iso(), nid),
                )
                self._conn.commit()
            results.append({"noteId": nid, "deleted": True, "freedBytes": sz})
        return {"results": results, "totalFreedBytes": total_freed, "freedMB": round(total_freed / (1024 * 1024), 2)}

    def stats(self) -> Dict[str, Any]:
        with self._lock:
            n_cnt = self._conn.execute("SELECT COUNT(*) FROM notes").fetchone()[0]
            k_cnt = self._conn.execute("SELECT COUNT(DISTINCT keyword) FROM keyword_index").fetchone()[0]
        return {"vaultDir": str(self.root), "noteCount": n_cnt, "uniqueKeywords": k_cnt}
