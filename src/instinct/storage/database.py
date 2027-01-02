"""SQLite connection and versioned schema management."""
from __future__ import annotations
import sqlite3
from pathlib import Path
SCHEMA_VERSION = 2
_SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
 id TEXT PRIMARY KEY, idempotency_key TEXT NOT NULL UNIQUE, task_type TEXT NOT NULL,
 payload_json TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('queued','running','succeeded','failed','cancelled')),
 attempts INTEGER NOT NULL DEFAULT 0 CHECK(attempts>=0), max_attempts INTEGER NOT NULL DEFAULT 3 CHECK(max_attempts>=1),
 result_json TEXT, error TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, started_at TEXT, finished_at TEXT,
 priority INTEGER NOT NULL DEFAULT 0, lease_owner TEXT, lease_token INTEGER NOT NULL DEFAULT 0,
 lease_expires_at TEXT, heartbeat_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_tasks_status_created ON tasks(status,created_at);
CREATE INDEX IF NOT EXISTS idx_tasks_schedule ON tasks(status,priority DESC,created_at ASC);
CREATE TABLE IF NOT EXISTS audit_events (
 id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT, event_type TEXT NOT NULL,
 details_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL, FOREIGN KEY(task_id) REFERENCES tasks(id)
);
"""
def connect(path: str | Path) -> sqlite3.Connection:
 p=Path(path); p.parent.mkdir(parents=True,exist_ok=True)
 c=sqlite3.connect(p,timeout=30); c.row_factory=sqlite3.Row
 c.execute("PRAGMA foreign_keys=ON"); c.execute("PRAGMA journal_mode=WAL"); c.execute("PRAGMA busy_timeout=30000")
 return c
def initialize(path: str | Path) -> None:
 with connect(path) as c:
  c.execute("CREATE TABLE IF NOT EXISTS schema_meta(version INTEGER NOT NULL)")
  row=c.execute("SELECT version FROM schema_meta LIMIT 1").fetchone()
  if row is None:
   c.executescript(_SCHEMA); c.execute("INSERT INTO schema_meta(version) VALUES (?)",(SCHEMA_VERSION,)); return
  version=row["version"]
  if version==1:
   cols={r["name"] for r in c.execute("PRAGMA table_info(tasks)")}
   for name,decl in {"priority":"INTEGER NOT NULL DEFAULT 0","lease_owner":"TEXT","lease_token":"INTEGER NOT NULL DEFAULT 0","lease_expires_at":"TEXT","heartbeat_at":"TEXT"}.items():
    if name not in cols: c.execute(f"ALTER TABLE tasks ADD COLUMN {name} {decl}")
   c.execute("UPDATE schema_meta SET version=?",(2,)); version=2
  if version!=SCHEMA_VERSION: raise RuntimeError(f"Database schema version {version} is not supported; expected {SCHEMA_VERSION}.")
  c.executescript(_SCHEMA)
