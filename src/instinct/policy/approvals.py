"""Approval request storage; callers must check approval before gated actions."""
from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ApprovalStore:
    def __init__(self, database_path: str):
        self.database_path = database_path
        with sqlite3.connect(database_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS approval_requests (
                    id TEXT PRIMARY KEY, action_type TEXT NOT NULL, description TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('pending','approved','rejected','expired')),
                    requested_by TEXT NOT NULL, decided_by TEXT, decision_note TEXT,
                    created_at TEXT NOT NULL, decided_at TEXT
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_approvals_status ON approval_requests(status,created_at)")

    def request(self, action_type: str, description: str, payload: dict[str, Any],
                requested_by: str) -> dict[str, Any]:
        if not all(x.strip() for x in (action_type, description, requested_by)):
            raise ValueError("action_type, description, and requested_by are required")
        approval_id, now = str(uuid.uuid4()), _now()
        with sqlite3.connect(self.database_path) as conn:
            conn.execute(
                """INSERT INTO approval_requests
                (id,action_type,description,payload_json,status,requested_by,created_at)
                VALUES(?,?,?,?, 'pending',?,?)""",
                (approval_id,action_type,description,
                 json.dumps(payload,ensure_ascii=False,sort_keys=True),requested_by,now)
            )
        return self.get(approval_id)

    def get(self, approval_id: str) -> dict[str, Any] | None:
        with sqlite3.connect(self.database_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute("SELECT * FROM approval_requests WHERE id=?", (approval_id,)).fetchone()
            return dict(row) if row else None

    def decide(self, approval_id: str, decision: str, decided_by: str,
               note: str = "") -> dict[str, Any]:
        if decision not in {"approved", "rejected"}:
            raise ValueError("Decision must be approved or rejected")
        if not decided_by.strip():
            raise ValueError("A decision maker is required")
        with sqlite3.connect(self.database_path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT status FROM approval_requests WHERE id=?", (approval_id,)).fetchone()
            if row is None:
                raise KeyError(approval_id)
            if row[0] != "pending":
                raise ValueError("Only pending requests can be decided")
            conn.execute(
                """UPDATE approval_requests SET status=?,decided_by=?,decision_note=?,decided_at=?
                WHERE id=?""",
                (decision,decided_by.strip(),note.strip(),_now(),approval_id)
            )
        return self.get(approval_id)

    def is_approved(self, approval_id: str) -> bool:
        request = self.get(approval_id)
        return bool(request and request["status"] == "approved")
