"""Principal-enforced execution boundary.

This boundary accepts only trusted runtime Principal objects. It is not a
sandbox against arbitrary Python code executing inside the same process.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from instinct.auth.identity import AgentIdentityRegistry, Principal
from instinct.auth.owner_auth import OwnerAuth

ACTION_CAPABILITIES = {
    "local_file_write": "local_file_write",
    "publish": "publish",
    "send_message": "send_message",
    "spend_money": "spend_money",
    "manage_credentials": "manage_credentials",
    "accept_contract": "accept_contract",
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def _digest(action_type: str, adapter: str, payload: dict[str, Any]) -> str:
    if not isinstance(payload, dict):
        raise ValueError("payload must be a JSON object")
    try:
        body = json.dumps(
            {"action_type": action_type, "adapter": adapter, "payload": payload},
            ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise ValueError("payload must contain only finite JSON values") from exc
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


class PrincipalExecutionGate:
    """Approval gate that derives authority exclusively from trusted principals."""

    def __init__(
        self, database_path: str, owner_auth: OwnerAuth,
        agent_identities: AgentIdentityRegistry,
    ) -> None:
        self.database_path = database_path
        self._owner_auth = owner_auth
        self._agents = agent_identities
        with sqlite3.connect(database_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS principal_approvals (
                    id TEXT PRIMARY KEY, action_type TEXT NOT NULL,
                    adapter TEXT NOT NULL, payload_digest TEXT NOT NULL,
                    requested_by TEXT NOT NULL, status TEXT NOT NULL
                        CHECK(status IN ('pending','approved','rejected','expired','consumed')),
                    created_at TEXT NOT NULL, expires_at TEXT NOT NULL,
                    decided_by TEXT, decided_at TEXT, consumed_at TEXT
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS principal_execution_audit (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, principal_id TEXT NOT NULL,
                    action TEXT NOT NULL, approval_id TEXT, payload_digest TEXT NOT NULL,
                    outcome TEXT NOT NULL, created_at TEXT NOT NULL
                )
            """)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.database_path, timeout=30, isolation_level=None)
        conn.execute("PRAGMA busy_timeout=30000")
        return conn

    def _active_agent(self, principal: Principal) -> bool:
        return (
            isinstance(principal, Principal) and principal.is_trusted()
            and self._agents.is_active(principal)
        )

    def _active_owner(self, principal: Principal) -> bool:
        return (
            isinstance(principal, Principal) and principal.is_trusted()
            and principal.kind == "owner"
            and "owner.approve" in principal.capabilities
            and self._owner_auth.is_principal_active(principal)
        )

    def request(
        self, principal: Principal, action_type: str, adapter: str,
        payload: dict[str, Any], ttl_seconds: int = 900,
    ) -> dict[str, Any]:
        if not self._active_agent(principal):
            raise PermissionError("active trusted agent principal required")
        capability = ACTION_CAPABILITIES.get(action_type)
        if capability is None:
            raise ValueError("unknown or non-gated action type")
        if capability not in principal.capabilities:
            raise PermissionError("agent capability denied")
        if not isinstance(adapter, str) or not adapter.strip() or ttl_seconds < 1:
            raise ValueError("adapter and positive ttl_seconds are required")
        digest = _digest(action_type, adapter, payload)
        now = _now()
        approval_id = str(uuid.uuid4())
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO principal_approvals VALUES(?,?,?,?,?,'pending',?,?,NULL,NULL,NULL)",
                (approval_id, action_type, adapter, digest, principal.principal_id,
                 _iso(now), _iso(now + timedelta(seconds=ttl_seconds))),
            )
        return self.get(approval_id)  # type: ignore[return-value]

    def get(self, approval_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute("SELECT * FROM principal_approvals WHERE id=?",
                               (approval_id,)).fetchone()
            return dict(row) if row else None

    def decide(self, approval_id: str, decision: str, principal: Principal) -> dict[str, Any]:
        if not self._active_owner(principal):
            raise PermissionError("active authenticated owner principal required")
        if decision not in {"approved", "rejected"}:
            raise ValueError("decision must be approved or rejected")
        now = _iso(_now())
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT status,requested_by,expires_at FROM principal_approvals WHERE id=?",
                (approval_id,),
            ).fetchone()
            if row is None:
                conn.rollback()
                raise KeyError(approval_id)
            if row[0] != "pending":
                conn.rollback()
                raise ValueError("only pending approvals can be decided")
            if row[2] <= now:
                conn.execute("UPDATE principal_approvals SET status='expired' WHERE id=?",
                             (approval_id,))
                conn.commit()
                raise ValueError("approval has expired")
            if row[1] == principal.principal_id:
                conn.rollback()
                raise PermissionError("requester cannot approve its own request")
            conn.execute(
                "UPDATE principal_approvals SET status=?,decided_by=?,decided_at=? WHERE id=?",
                (decision, principal.principal_id, now, approval_id),
            )
            conn.commit()
        return self.get(approval_id)  # type: ignore[return-value]

    def authorize_and_execute(
        self, principal: Principal, action_type: str, adapter: str,
        payload: dict[str, Any], executor: Callable[[], Any],
        approval_id: str | None = None,
    ) -> Any:
        if not self._active_agent(principal):
            raise PermissionError("active trusted agent principal required")
        capability = ACTION_CAPABILITIES.get(action_type)
        digest = _digest(action_type, adapter, payload)
        if capability is None or capability not in principal.capabilities:
            self._audit(principal.principal_id, action_type, approval_id, digest,
                        "denied_capability")
            raise PermissionError("capability denied")
        if approval_id is None:
            self._audit(principal.principal_id, action_type, None, digest,
                        "denied_missing_approval")
            raise PermissionError("owner approval required")
        now = _iso(_now())
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT action_type,adapter,payload_digest,status,expires_at,requested_by "
                "FROM principal_approvals WHERE id=?", (approval_id,),
            ).fetchone()
            if row is None:
                conn.rollback()
                self._audit(principal.principal_id, action_type, approval_id, digest,
                            "denied_missing_approval")
                raise PermissionError("approval not found")
            if row[0] != action_type or row[1] != adapter or not hmac.compare_digest(row[2], digest):
                conn.rollback()
                self._audit(principal.principal_id, action_type, approval_id, digest,
                            "denied_payload_mismatch")
                raise PermissionError("approval does not match exact action payload")
            if row[5] != principal.principal_id:
                conn.rollback()
                self._audit(principal.principal_id, action_type, approval_id, digest,
                            "denied_requester_mismatch")
                raise PermissionError("approval belongs to a different principal")
            if row[3] != "approved":
                conn.rollback()
                self._audit(principal.principal_id, action_type, approval_id, digest,
                            "denied_status")
                raise PermissionError("approval is not available")
            if row[4] <= now:
                conn.execute("UPDATE principal_approvals SET status='expired' WHERE id=?",
                             (approval_id,))
                conn.commit()
                self._audit(principal.principal_id, action_type, approval_id, digest,
                            "denied_expired")
                raise PermissionError("approval expired")
            conn.execute(
                "UPDATE principal_approvals SET status='consumed',consumed_at=? "
                "WHERE id=? AND status='approved'", (now, approval_id),
            )
            conn.commit()
        self._audit(principal.principal_id, action_type, approval_id, digest, "authorized")
        return executor()

    def record_denial(self, principal_id: str, action: str, outcome: str) -> None:
        self._audit(principal_id, action, None, "0" * 64, outcome)

    def _audit(self, principal_id: str, action: str, approval_id: str | None,
               digest: str, outcome: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO principal_execution_audit"
                "(principal_id,action,approval_id,payload_digest,outcome,created_at) "
                "VALUES(?,?,?,?,?,?)",
                (principal_id, action, approval_id, digest, outcome, _iso(_now())),
            )

    def audit_events(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            return [dict(row) for row in conn.execute(
                "SELECT * FROM principal_execution_audit ORDER BY id"
            ).fetchall()]
