"""Central registry for trusted adapter operations."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from instinct.policy.execution_gate import ACTION_CAPABILITIES, ExecutionGate


@dataclass(frozen=True)
class AdapterOperation:
    """Static trusted declaration for one adapter operation."""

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
                raise ValueError("side-effecting operations require a known action_type")
            if ACTION_CAPABILITIES[self.action_type] != self.required_capability:
                raise ValueError("action_type and required_capability do not match")
        elif self.action_type is not None:
            raise ValueError("read-only operations cannot declare a side-effect action_type")


class AdapterRegistry:
    """Expose registered operations without exposing raw handlers to callers."""

    def __init__(self, gate: ExecutionGate,
                 grants: dict[str, set[str]] | None = None):
        self._gate = gate
        self._grants = {actor: frozenset(values) for actor, values in (grants or {}).items()}
        self._operations: dict[tuple[str, str], AdapterOperation] = {}

    def register(self, operation: AdapterOperation) -> None:
        key = (operation.adapter, operation.operation)
        if key in self._operations:
            raise ValueError(f"adapter operation already registered: {key}")
        self._operations[key] = operation

    def invoke(self, actor: str, adapter: str, operation: str,
               payload: dict[str, Any], approval_id: str | None = None) -> Any:
        if not isinstance(payload, dict):
            raise ValueError("payload must be a JSON object")
        if not isinstance(actor, str) or not actor.strip():
            raise PermissionError("authenticated actor required")
        declaration = self._operations.get((adapter, operation))
        if declaration is None:
            raise PermissionError("adapter operation is not registered")

        if declaration.side_effecting:
            assert declaration.action_type is not None
            return self._gate.authorize_and_execute(
                actor=actor,
                action_type=declaration.action_type,
                adapter=adapter,
                payload=payload,
                executor=lambda: declaration.handler(payload),
                approval_id=approval_id,
            )

        if declaration.required_capability not in self._grants.get(actor, ()):
            self._gate._audit(actor, f"{adapter}.{operation}", None, "0" * 64,
                              "denied_capability")
            raise PermissionError("read capability denied")
        return declaration.handler(payload)
