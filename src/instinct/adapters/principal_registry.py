"""Adapter registry that accepts only trusted runtime principals."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from instinct.auth.identity import AgentIdentityRegistry, Principal
from instinct.policy.principal_execution import ACTION_CAPABILITIES, PrincipalExecutionGate


@dataclass(frozen=True)
class PrincipalAdapterOperation:
    adapter: str
    operation: str
    handler: Callable[[dict[str, Any]], Any]
    side_effecting: bool
    required_capability: str
    action_type: str | None = None

    def __post_init__(self) -> None:
        if not all(isinstance(value, str) and value.strip()
                   for value in (self.adapter, self.operation, self.required_capability)):
            raise ValueError("adapter, operation, and capability are required")
        if not callable(self.handler):
            raise ValueError("handler must be callable")
        if self.side_effecting:
            if self.action_type not in ACTION_CAPABILITIES:
                raise ValueError("side-effecting operations require a known action type")
            if ACTION_CAPABILITIES[self.action_type] != self.required_capability:
                raise ValueError("action type and capability do not match")
        elif self.action_type is not None:
            raise ValueError("read-only operations cannot declare an action type")


class PrincipalAdapterRegistry:
    def __init__(
        self, gate: PrincipalExecutionGate, identities: AgentIdentityRegistry,
    ) -> None:
        self._gate = gate
        self._identities = identities
        self._operations: dict[tuple[str, str], PrincipalAdapterOperation] = {}

    def register(self, operation: PrincipalAdapterOperation) -> None:
        key = (operation.adapter, operation.operation)
        if key in self._operations:
            raise ValueError(f"adapter operation already registered: {key}")
        self._operations[key] = operation

    def invoke(
        self, principal: Principal, adapter: str, operation: str,
        payload: dict[str, Any], approval_id: str | None = None,
    ) -> Any:
        if not isinstance(principal, Principal) or not principal.is_trusted():
            raise PermissionError("trusted principal required")
        if principal.kind != "agent" or not self._identities.is_active(principal):
            raise PermissionError("active agent principal required")
        if not isinstance(payload, dict):
            raise ValueError("payload must be a JSON object")
        declaration = self._operations.get((adapter, operation))
        if declaration is None:
            raise PermissionError("adapter operation is not registered")
        if declaration.required_capability not in principal.capabilities:
            self._gate.record_denial(principal.principal_id, f"{adapter}.{operation}",
                                     "denied_capability")
            raise PermissionError("operation capability denied")
        if declaration.side_effecting:
            assert declaration.action_type is not None
            return self._gate.authorize_and_execute(
                principal, declaration.action_type, adapter, payload,
                lambda: declaration.handler(payload), approval_id,
            )
        return declaration.handler(payload)
