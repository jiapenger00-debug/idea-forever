"""SQLite 存储：每条灵感一行。每次操作开一个短连接，配合全局锁，天然线程安全。"""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Iterator

from . import config

STATUSES: dict[str, str] = {
    "inbox": "待充实",
    "planned": "有方案",
    "doing": "进行中",
    "done": "已完成",
    "archived": "已归档",
}

_LOCK = threading.Lock()

_SCHEMA = """
CREATE TABLE IF NOT EXISTS ideas (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    content       TEXT    NOT NULL,
    title         TEXT    NOT NULL DEFAULT '',
    tags          TEXT    NOT NULL DEFAULT '[]',
    status        TEXT    NOT NULL DEFAULT 'inbox',
    pinned        INTEGER NOT NULL DEFAULT 0,
    enriched      TEXT    NOT NULL DEFAULT '',
    plan          TEXT    NOT NULL DEFAULT '',
    polished      TEXT    NOT NULL DEFAULT '',
    ai_updated_at TEXT,
    created_at    TEXT    NOT NULL,
    updated_at    TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ideas_created ON ideas(created_at DESC);
"""


@contextmanager
def _db() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(str(config.db_path()), timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["pinned"] = bool(data["pinned"])
    try:
        tags = json.loads(data.get("tags") or "[]")
    except json.JSONDecodeError:
        tags = []
    data["tags"] = [str(tag) for tag in tags] if isinstance(tags, list) else []
    data["status_label"] = STATUSES.get(data.get("status", ""), "待充实")
    return data


def init_db() -> None:
    with _LOCK, _db() as conn:
        conn.executescript(_SCHEMA)
        # 旧库补 polished 列（AI 润色结果）
        columns = {row[1] for row in conn.execute("PRAGMA table_info(ideas)")}
        if "polished" not in columns:
            conn.execute("ALTER TABLE ideas ADD COLUMN polished TEXT NOT NULL DEFAULT ''")


def make_title(content: str) -> str:
    for line in content.splitlines():
        stripped = line.strip()
        if stripped:
            return stripped if len(stripped) <= 24 else stripped[:24] + "…"
    return "未命名灵感"


def add_idea(content: str, tags: list[str] | None = None) -> dict[str, Any]:
    content = (content or "").strip()
    if not content:
        raise ValueError("灵感内容是空的")
    now = _now()
    with _LOCK, _db() as conn:
        cursor = conn.execute(
            "INSERT INTO ideas (content, title, tags, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (
                content,
                make_title(content),
                json.dumps(tags or [], ensure_ascii=False),
                now,
                now,
            ),
        )
        idea_id = cursor.lastrowid
    idea = get_idea(int(idea_id))
    assert idea is not None
    return idea


def get_idea(idea_id: int) -> dict[str, Any] | None:
    with _LOCK, _db() as conn:
        row = conn.execute("SELECT * FROM ideas WHERE id = ?", (idea_id,)).fetchone()
    return _row_to_dict(row) if row else None


def list_ideas(query: str = "", status: str = "") -> list[dict[str, Any]]:
    sql = "SELECT * FROM ideas WHERE 1 = 1"
    params: list[Any] = []
    if status:
        sql += " AND status = ?"
        params.append(status)
    query = (query or "").strip()
    if query:
        like = f"%{query}%"
        sql += " AND (content LIKE ? OR enriched LIKE ? OR plan LIKE ? OR tags LIKE ?)"
        params.extend([like, like, like, like])
    sql += " ORDER BY pinned DESC, created_at DESC, id DESC"

    with _LOCK, _db() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [_row_to_dict(row) for row in rows]


def update_idea(
    idea_id: int, content: str | None = None, tags: list[str] | None = None
) -> dict[str, Any] | None:
    idea = get_idea(idea_id)
    if idea is None:
        return None

    fields: dict[str, Any] = {"updated_at": _now()}
    if content is not None:
        content = content.strip()
        if not content:
            raise ValueError("灵感内容是空的")
        fields["content"] = content
        fields["title"] = make_title(content)
    if tags is not None:
        fields["tags"] = json.dumps(tags, ensure_ascii=False)

    assignments = ", ".join(f"{key} = ?" for key in fields)
    params = list(fields.values()) + [idea_id]
    with _LOCK, _db() as conn:
        conn.execute(f"UPDATE ideas SET {assignments} WHERE id = ?", params)
    return get_idea(idea_id)


def set_pinned(idea_id: int, pinned: bool) -> dict[str, Any] | None:
    with _LOCK, _db() as conn:
        conn.execute(
            "UPDATE ideas SET pinned = ?, updated_at = ? WHERE id = ?",
            (1 if pinned else 0, _now(), idea_id),
        )
    return get_idea(idea_id)


def set_status(idea_id: int, status: str) -> dict[str, Any] | None:
    if status not in STATUSES:
        raise ValueError(f"未知状态：{status}")
    with _LOCK, _db() as conn:
        conn.execute(
            "UPDATE ideas SET status = ?, updated_at = ? WHERE id = ?",
            (status, _now(), idea_id),
        )
    return get_idea(idea_id)


def set_plan(idea_id: int, plan: str) -> dict[str, Any] | None:
    """改写方案文本（勾选步骤时用）。"""
    with _LOCK, _db() as conn:
        conn.execute(
            "UPDATE ideas SET plan = ?, updated_at = ? WHERE id = ?",
            (plan, _now(), idea_id),
        )
    return get_idea(idea_id)


def set_polished(idea_id: int, text: str) -> dict[str, Any] | None:
    """写入 / 清空 AI 润色结果。"""
    with _LOCK, _db() as conn:
        conn.execute(
            "UPDATE ideas SET polished = ?, updated_at = ? WHERE id = ?",
            (text, _now(), idea_id),
        )
    return get_idea(idea_id)


def save_ai_result(idea_id: int, enriched: str, plan: str) -> dict[str, Any] | None:
    idea = get_idea(idea_id)
    if idea is None:
        return None
    now = _now()
    status = idea["status"]
    if status == "inbox" and plan.strip():
        status = "planned"
    with _LOCK, _db() as conn:
        conn.execute(
            "UPDATE ideas SET enriched = ?, plan = ?, status = ?, ai_updated_at = ?,"
            " updated_at = ? WHERE id = ?",
            (enriched, plan, status, now, now, idea_id),
        )
    return get_idea(idea_id)


def delete_idea(idea_id: int) -> bool:
    with _LOCK, _db() as conn:
        cursor = conn.execute("DELETE FROM ideas WHERE id = ?", (idea_id,))
    return cursor.rowcount > 0


def export_markdown(idea: dict[str, Any]) -> str:
    parts = [f"# {idea.get('title') or '未命名灵感'}", "", idea.get("content", "")]
    enriched = (idea.get("enriched") or "").strip()
    if enriched:
        parts += ["", "## 灵感充实", "", enriched]
    plan = (idea.get("plan") or "").strip()
    if plan:
        parts += ["", "## 落地方案", "", plan]
    return "\n".join(parts)
