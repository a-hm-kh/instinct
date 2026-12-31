"""Durable, searchable memory records with explicit provenance."""
from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class MemoryStore:
    def __init__(self, database_path: str):
        self.database_path = database_path
        with sqlite3.connect(database_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS memories (
                    id TEXT PRIMARY KEY, category TEXT NOT NULL, subject TEXT NOT NULL,
                    content TEXT NOT NULL, source TEXT NOT NULL DEFAULT '',
                    confidence REAL NOT NULL CHECK(confidence >= 0 AND confidence <= 1),
                    status TEXT NOT NULL CHECK(status IN ('active','superseded','archived')),
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_memories_subject ON memories(subject,status)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_memories_category ON memories(category,status)")

    def add(self, category: str, subject: str, content: str, *,
            source: str = "", confidence: float = 1.0) -> dict[str, Any]:
        if not category.strip() or not subject.strip() or not content.strip():
            raise ValueError("category, subject, and content must be non-empty")
        if not 0 <= confidence <= 1:
            raise ValueError("confidence must be between 0 and 1")
        memory_id, now = str(uuid.uuid4()), _now()
        with sqlite3.connect(self.database_path) as conn:
            conn.execute(
                """INSERT INTO memories
                (id,category,subject,content,source,confidence,status,created_at,updated_at)
                VALUES(?,?,?,?,?,?,'active',?,?)""",
                (memory_id,category.strip(),subject.strip(),content.strip(),source.strip(),confidence,now,now)
            )
        return self.get(memory_id)

    def get(self, memory_id: str) -> dict[str, Any] | None:
        with sqlite3.connect(self.database_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute("SELECT * FROM memories WHERE id=?", (memory_id,)).fetchone()
            return dict(row) if row else None

    def search(self, query: str = "", category: str | None = None) -> list[dict[str, Any]]:
        with sqlite3.connect(self.database_path) as conn:
            conn.row_factory = sqlite3.Row
            sql = "SELECT * FROM memories WHERE status='active'"
            params: list[Any] = []
            if query.strip():
                sql += " AND (subject LIKE ? OR content LIKE ?)"
                term = f"%{query.strip()}%"
                params.extend([term, term])
            if category:
                sql += " AND category=?"
                params.append(category)
            sql += " ORDER BY updated_at DESC"
            return [dict(row) for row in conn.execute(sql, params).fetchall()]

    def set_status(self, memory_id: str, status: str) -> dict[str, Any]:
        if status not in {"active", "superseded", "archived"}:
            raise ValueError("Invalid memory status")
        with sqlite3.connect(self.database_path) as conn:
            cur = conn.execute("UPDATE memories SET status=?,updated_at=? WHERE id=?",
                               (status,_now(),memory_id))
            if cur.rowcount != 1:
                raise KeyError(memory_id)
        return self.get(memory_id)
