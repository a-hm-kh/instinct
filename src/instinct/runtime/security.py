"""Trusted composition root for Instinct's local security services.

Only trusted application startup code should construct this runtime. Model
outputs must never supply agent grants, database paths, or handler objects.
This is an in-process composition boundary, not a sandbox.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from instinct.adapters.principal_registry import PrincipalAdapterRegistry
from instinct.auth.identity import AgentIdentityRegistry, Principal
from instinct.auth.owner_auth import OwnerAuth
from instinct.policy.principal_execution import PrincipalExecutionGate


@dataclass(frozen=True)
class SecurityRuntime:
    """Connected authentication, identity, approval, and adapter services."""

    owner_auth: OwnerAuth
    agent_identities: AgentIdentityRegistry
    execution_gate: PrincipalExecutionGate
    adapters: PrincipalAdapterRegistry

    def authenticate_owner(self, session_token: str) -> Principal:
        principal = self.owner_auth.authenticate_principal(session_token)
        if principal is None:
            raise PermissionError("valid active owner session required")
        return principal

    def issue_agent(self, agent_id: str) -> Principal:
        return self.agent_identities.issue(agent_id)

    def revoke_agent(self, agent_id: str) -> bool:
        return self.agent_identities.revoke(agent_id)


def build_security_runtime(
    database_path: str | Path,
    agent_grants: dict[str, Iterable[str]],
    *,
    session_ttl_seconds: int = 12 * 60 * 60,
) -> SecurityRuntime:
    """Build the only supported, principal-enforced security service graph.

    Agent grants are trusted startup configuration, never runtime/model input.
    """
    path = Path(database_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    owner_auth = OwnerAuth(path, session_ttl_seconds=session_ttl_seconds)
    identities = AgentIdentityRegistry(agent_grants)
    gate = PrincipalExecutionGate(str(path), owner_auth, identities)
    adapters = PrincipalAdapterRegistry(gate, identities)
    return SecurityRuntime(owner_auth, identities, gate, adapters)
