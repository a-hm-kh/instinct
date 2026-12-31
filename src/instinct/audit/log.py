"""Append-only audit event writer and reader."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from typing import Any


class AuditLog:
    def __init__(self, database_path: str):
        self.database_path = database_path
        with sqlite3.connect(database_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS system_audit_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, actor TEXT NOT NULL,
                    action TEXT NOT NULL, resource_type TEXT NOT NULL,
                    resource_id TEXT NOT NULL DEFAULT '', details_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_system_audit_time ON system_audit_events(created_at)")

    def record(self, actor: str, action: str, resource_type: str,
               resource_id: str = "", details: dict[str, Any] | None = None) -> int:
        if not actor.strip() or not action.strip() or not resource_type.strip():
            raise ValueError("actor, action, and resource_type are required")
        created_at = datetime.now(timezone.utc).isoformat()
        with sqlite3.connect(self.database_path) as conn:
            cur = conn.execute(
                """INSERT INTO system_audit_events
                (actor,action,resource_type,resource_id,details_json,created_at)
                VALUES(?,?,?,?,?,?)""",
                (actor,action,resource_type,resource_id,
                 json.dumps(details or {},ensure_ascii=False,sort_keys=True),created_at)
            )
            return int(cur.lastrowid)

    def list(self, resource_type: str | None = None) -> list[dict[str, Any]]:
        with sqlite3.connect(self.database_path) as conn:
            conn.row_factory = sqlite3.Row
            if resource_type:
                rows = conn.execute("SELECT * FROM system_audit_events WHERE resource_type=? ORDER BY id",
                                    (resource_type,)).fetchall()
            else:
                rows = conn.execute("SELECT * FROM system_audit_events ORDER BY id").fetchall()
            return [dict(row) for row in rows]
