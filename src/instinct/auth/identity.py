""""Trusted runtime principals for the local Instinct process.

Principal objects are issued by trusted runtime services, never from model
arguments. This is an in-process boundary, not a sandbox against arbitrary
Python code executing inside the application.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable


_PRINCIPAL_SEAL = object()


@dataclass(frozen=True, init=False)
class Principal:
    principal_id: str
    kind: str
    capabilities: frozenset[str]
    session_id: str | None
    _seal: object

    def __init__(
        self,
        principal_id: str,
        kind: str,
        capabilities: Iterable[str],
        session_id: str | None,
        *,
        _seal: object | None = None,
    ) -> None:
        if _seal is not _PRINCIPAL_SEAL:
            raise PermissionError("principals must be issued by a trusted identity service")
        if not isinstance(principal_id, str) or not principal_id.strip():
            raise ValueError("principal_id is required")
        if kind not in {"owner", "agent"}:
            raise ValueError("unsupported principal kind")
        caps = frozenset(capabilities)
        if any(not isinstance(cap, str) or not cap.strip() for cap in caps):
            raise ValueError("capabilities must be non-empty strings")
        if kind == "owner" and not session_id:
            raise ValueError("owner principals must be bound to an authenticated session")
        if kind == "agent" and session_id is not None:
            raise ValueError("agent principals cannot carry owner sessions")
        object.__setattr__(self, "principal_id", principal_id)
        object.__setattr__(self, "kind", kind)
        object.__setattr__(self, "capabilities", caps)
        object.__setattr__(self, "session_id", session_id)
        object.__setattr__(self, "_seal", _PRINCIPAL_SEAL)

    def is_trusted(self) -> bool:
        return self._seal is _PRINCIPAL_SEAL


def _issue_owner_principal(session_id: str) -> Principal:
    """Internal issuer used after OwnerAuth validates a live session."""
    if not isinstance(session_id, str) or not session_id:
        raise ValueError("session_id is required")
    return Principal(
        "owner", "owner", frozenset({"owner.approve", "owner.admin"}),
        session_id, _seal=_PRINCIPAL_SEAL,
    )


class AgentIdentityRegistry:
    """Issue and revoke agent identities from trusted, preconfigured grants."""

    def __init__(self, grants: dict[str, Iterable[str]]) -> None:
        normalized: dict[str, frozenset[str]] = {}
        for agent_id, capabilities in grants.items():
            if not isinstance(agent_id, str) or not agent_id.strip():
                raise ValueError("agent IDs must be non-empty strings")
            caps = frozenset(capabilities)
            if any(not isinstance(cap, str) or not cap.strip() for cap in caps):
                raise ValueError("capabilities must be non-empty strings")
            if "owner.approve" in caps or "owner.admin" in caps:
                raise PermissionError("agent grants cannot include owner capabilities")
            normalized[agent_id] = caps
        self._grants = normalized
        self._revoked: set[str] = set()

    def issue(self, agent_id: str) -> Principal:
        if agent_id in self._revoked:
            raise PermissionError("agent identity is revoked")
        try:
            capabilities = self._grants[agent_id]
        except KeyError as exc:
            raise PermissionError("agent is not registered") from exc
        return Principal(
            agent_id, "agent", capabilities, None, _seal=_PRINCIPAL_SEAL
        )

    def revoke(self, agent_id: str) -> bool:
        if agent_id not in self._grants or agent_id in self._revoked:
            return False
        self._revoked.add(agent_id)
        return True

    def is_active(self, principal: Principal) -> bool:
        return (
            isinstance(principal, Principal)
            and principal.is_trusted()
            and principal.kind == "agent"
            and principal.principal_id in self._grants
            and principal.principal_id not in self._revoked
            and principal.capabilities == self._grants[principal.principal_id]
        )
