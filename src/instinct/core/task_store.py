"""Persistent task lifecycle with idempotent enqueue and crash recovery."""
from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any

from instinct.storage.database import connect, initialize

_STATUSES = {"queued", "running", "succeeded", "failed", "cancelled"}
_TRANSITIONS = {
    "queued": {"running", "failed", "cancelled"},
    "running": {"succeeded", "failed", "queued", "cancelled"},
    "succeeded": set(),
    "failed": {"queued"},
    "cancelled": set(),
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class TaskStore:
    def __init__(self, database_path: str):
        self.database_path = database_path
        initialize(database_path)

    def enqueue(
        self,
        task_type: str,
        payload: dict[str, Any],
        idempotency_key: str,
        max_attempts: int = 3,
    ) -> dict[str, Any]:
        if not task_type.strip() or not idempotency_key.strip():
            raise ValueError("task_type and idempotency_key must be non-empty")
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        now = _now()
        task_id = str(uuid.uuid4())
        payload_json = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        with connect(self.database_path) as conn:
            conn.execute(
                """INSERT OR IGNORE INTO tasks
                (id, idempotency_key, task_type, payload_json, status,
                 max_attempts, created_at, updated_at)
                VALUES (?, ?, ?, ?, 'queued', ?, ?, ?)""",
                (task_id, idempotency_key, task_type, payload_json,
                 max_attempts, now, now),
            )
            row = conn.execute(
                "SELECT * FROM tasks WHERE idempotency_key = ?",
                (idempotency_key,),
            ).fetchone()
            return dict(row)

    def get(self, task_id: str) -> dict[str, Any] | None:
        with connect(self.database_path) as conn:
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            return dict(row) if row else None

    def list(self, status: str | None = None) -> list[dict[str, Any]]:
        if status is not None and status not in _STATUSES:
            raise ValueError(f"Unknown status: {status}")
        with connect(self.database_path) as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM tasks WHERE status = ? ORDER BY created_at",
                    (status,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM tasks ORDER BY created_at"
                ).fetchall()
            return [dict(row) for row in rows]

    def transition(
        self,
        task_id: str,
        new_status: str,
        *,
        result: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> dict[str, Any]:
        if new_status not in _STATUSES:
            raise ValueError(f"Unknown status: {new_status}")
        now = _now()
        with connect(self.database_path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if row is None:
                raise KeyError(task_id)
            old_status = row["status"]
            if new_status not in _TRANSITIONS[old_status]:
                raise ValueError(f"Invalid task transition: {old_status} -> {new_status}")
            attempts = row["attempts"] + (1 if new_status == "running" else 0)
            if new_status == "running" and attempts > row["max_attempts"]:
                raise ValueError("Task has reached its maximum attempts")
            started_at = now if new_status == "running" else row["started_at"]
            finished_at = now if new_status in {"succeeded", "failed", "cancelled"} else None
            result_json = json.dumps(result, ensure_ascii=False, sort_keys=True) if result is not None else row["result_json"]
            conn.execute(
                """UPDATE tasks SET status=?, attempts=?, result_json=?, error=?,
                updated_at=?, started_at=?, finished_at=? WHERE id=?""",
                (new_status, attempts, result_json, error, now, started_at, finished_at, task_id),
            )
            conn.execute(
                """INSERT INTO audit_events(task_id, event_type, details_json, created_at)
                VALUES (?, ?, ?, ?)""",
                (task_id, f"task.{new_status}",
                 json.dumps({"from": old_status, "to": new_status}, sort_keys=True), now),
            )
            updated = conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
            return dict(updated)

    def recover_interrupted(self) -> int:
        """Requeue interrupted work after process restart, unless attempts are exhausted."""
        now = _now()
        with connect(self.database_path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            rows = conn.execute("SELECT id, attempts, max_attempts FROM tasks WHERE status='running'").fetchall()
            for row in rows:
                status = "queued" if row["attempts"] < row["max_attempts"] else "failed"
                finished = now if status == "failed" else None
                conn.execute(
                    """UPDATE tasks SET status=?, error=?, updated_at=?, finished_at=?
                    WHERE id=?""",
                    (status, "Recovered after interrupted execution", now, finished, row["id"]),
                )
                conn.execute(
                    """INSERT INTO audit_events(task_id, event_type, details_json, created_at)
                    VALUES (?, 'task.recovered', ?, ?)""",
                    (row["id"], json.dumps({"new_status": status}), now),
                )
            return len(rows)
