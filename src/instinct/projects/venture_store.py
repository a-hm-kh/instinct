"""Persistent venture registry with guarded lifecycle and evidence trail."""
from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any

_STAGES = {
    "discovered", "researching", "validated_for_experiment", "building",
    "testing", "launch_validation", "revenue_generating",
    "stable_profitable", "closed",
}
_TRANSITIONS = {
    "discovered": {"researching", "closed"},
    "researching": {"validated_for_experiment", "closed"},
    "validated_for_experiment": {"building", "researching", "closed"},
    "building": {"testing", "closed"},
    "testing": {"building", "launch_validation", "closed"},
    "launch_validation": {"building", "revenue_generating", "closed"},
    "revenue_generating": {"stable_profitable", "building", "closed"},
    "stable_profitable": {"closed"},
    "closed": set(),
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class VentureStore:
    def __init__(self, database_path: str):
        self.database_path = database_path
        with sqlite3.connect(database_path) as conn:
            conn.execute("PRAGMA foreign_keys=ON")
            conn.executescript("""
            CREATE TABLE IF NOT EXISTS ventures (
                id TEXT PRIMARY KEY, name TEXT NOT NULL,
                summary TEXT NOT NULL DEFAULT '',
                stage TEXT NOT NULL CHECK(stage IN (
                    'discovered','researching','validated_for_experiment',
                    'building','testing','launch_validation',
                    'revenue_generating','stable_profitable','closed')),
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                closed_reason TEXT
            );
            CREATE TABLE IF NOT EXISTS venture_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                venture_id TEXT NOT NULL REFERENCES ventures(id),
                event_type TEXT NOT NULL, details_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS venture_evidence (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                venture_id TEXT NOT NULL REFERENCES ventures(id),
                evidence_type TEXT NOT NULL, description TEXT NOT NULL,
                source TEXT NOT NULL DEFAULT '',
                verified INTEGER NOT NULL DEFAULT 0 CHECK(verified IN (0,1)),
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_ventures_stage ON ventures(stage);
            CREATE INDEX IF NOT EXISTS idx_venture_events_venture ON venture_events(venture_id);
            """)

    def create(self, name: str, summary: str = "") -> dict[str, Any]:
        if not name.strip():
            raise ValueError("Venture name must be non-empty")
        venture_id, now = str(uuid.uuid4()), _now()
        with sqlite3.connect(self.database_path) as conn:
            conn.execute(
                "INSERT INTO ventures(id,name,summary,stage,created_at,updated_at) VALUES(?,?,?,'discovered',?,?)",
                (venture_id, name.strip(), summary.strip(), now, now),
            )
            conn.execute(
                "INSERT INTO venture_events(venture_id,event_type,details_json,created_at) VALUES(?,?,?,?)",
                (venture_id, "venture.created", json.dumps({"stage":"discovered"}), now),
            )
        return self.get(venture_id)

    def get(self, venture_id: str) -> dict[str, Any] | None:
        with sqlite3.connect(self.database_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute("SELECT * FROM ventures WHERE id=?", (venture_id,)).fetchone()
            return dict(row) if row else None

    def list(self, stage: str | None = None) -> list[dict[str, Any]]:
        if stage is not None and stage not in _STAGES:
            raise ValueError(f"Unknown venture stage: {stage}")
        with sqlite3.connect(self.database_path) as conn:
            conn.row_factory = sqlite3.Row
            if stage:
                rows = conn.execute("SELECT * FROM ventures WHERE stage=? ORDER BY created_at", (stage,)).fetchall()
            else:
                rows = conn.execute("SELECT * FROM ventures ORDER BY created_at").fetchall()
            return [dict(row) for row in rows]

    def transition(self, venture_id: str, stage: str, reason: str | None = None) -> dict[str, Any]:
        if stage not in _STAGES:
            raise ValueError(f"Unknown venture stage: {stage}")
        now = _now()
        with sqlite3.connect(self.database_path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM ventures WHERE id=?", (venture_id,)).fetchone()
            if row is None:
                raise KeyError(venture_id)
            old_stage = row[3]
            if stage not in _TRANSITIONS[old_stage]:
                raise ValueError(f"Invalid venture transition: {old_stage} -> {stage}")
            if stage == "closed" and not (reason and reason.strip()):
                raise ValueError("A documented reason is required to close a venture")
            conn.execute(
                "UPDATE ventures SET stage=?,updated_at=?,closed_reason=? WHERE id=?",
                (stage, now, reason.strip() if stage == "closed" else None, venture_id),
            )
            conn.execute(
                "INSERT INTO venture_events(venture_id,event_type,details_json,created_at) VALUES(?,?,?,?)",
                (venture_id, "venture.stage_changed",
                 json.dumps({"from":old_stage,"to":stage,"reason":reason}, ensure_ascii=False), now),
            )
        return self.get(venture_id)

    def add_evidence(self, venture_id: str, evidence_type: str, description: str,
                     source: str = "", verified: bool = False) -> int:
        if not evidence_type.strip() or not description.strip():
            raise ValueError("Evidence type and description must be non-empty")
        with sqlite3.connect(self.database_path) as conn:
            if conn.execute("SELECT 1 FROM ventures WHERE id=?", (venture_id,)).fetchone() is None:
                raise KeyError(venture_id)
            cur = conn.execute(
                """INSERT INTO venture_evidence
                (venture_id,evidence_type,description,source,verified,created_at)
                VALUES(?,?,?,?,?,?)""",
                (venture_id,evidence_type.strip(),description.strip(),source.strip(),int(verified),_now()),
            )
            return int(cur.lastrowid)

    def evidence(self, venture_id: str) -> list[dict[str, Any]]:
        with sqlite3.connect(self.database_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT * FROM venture_evidence WHERE venture_id=? ORDER BY id", (venture_id,)
            ).fetchall()
            return [dict(row) for row in rows]
