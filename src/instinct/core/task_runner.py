"""Trusted, bounded task dispatcher over the durable task store.

Routes are trusted startup configuration. Task payloads select data only; they
cannot select an agent, adapter, operation, or handler.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from instinct.adapters.principal_registry import PrincipalAdapterRegistry
from instinct.auth.identity import AgentIdentityRegistry
from instinct.core.task_store import TaskStore


@dataclass(frozen=True)
class TaskRoute:
    task_type: str
    agent_id: str
    adapter: str
    operation: str

    def __post_init__(self) -> None:
        if not all(isinstance(value, str) and value.strip() for value in (
            self.task_type, self.agent_id, self.adapter, self.operation
        )):
            raise ValueError("task route fields must be non-empty strings")


class TaskRunner:
    """Execute one queued task through a pre-registered principal adapter."""

    def __init__(
        self,
        store: TaskStore,
        adapters: PrincipalAdapterRegistry,
        identities: AgentIdentityRegistry,
    ) -> None:
        self._store = store
        self._adapters = adapters
        self._identities = identities
        self._routes: dict[str, TaskRoute] = {}

    def register_route(self, route: TaskRoute) -> None:
        if route.task_type in self._routes:
            raise ValueError(f"task route already registered: {route.task_type}")
        self._routes[route.task_type] = route

    def run_task(self, task_id: str) -> dict[str, Any]:
        task = self._store.get(task_id)
        if task is None:
            raise KeyError(task_id)
        if task["status"] != "queued":
            return task
        route = self._routes.get(task["task_type"])
        if route is None:
            raise PermissionError("task type has no trusted execution route")

        try:
            running = self._store.transition(task_id, "running")
        except ValueError:
            # Another worker may have claimed it after our initial read.
            return self._store.get(task_id) or task

        try:
            payload = json.loads(running["payload_json"])
            if not isinstance(payload, dict):
                raise ValueError("task payload must be a JSON object")
            approval_id = payload.pop("_approval_id", None)
            if approval_id is not None and not isinstance(approval_id, str):
                raise ValueError("_approval_id must be a string")
            principal = self._identities.issue(route.agent_id)
            result = self._adapters.invoke(
                principal, route.adapter, route.operation, payload, approval_id
            )
            if result is None:
                result = {"ok": True}
            if not isinstance(result, dict):
                raise ValueError("task handlers must return a JSON object")
            return self._store.transition(task_id, "succeeded", result=result)
        except Exception as exc:
            # Never auto-retry here. A consumed approval prevents a side-effect
            # task from replaying after an uncertain crash; owner reconciliation
            # and a fresh approval are required before a new attempt.
            return self._store.transition(
                task_id, "failed",
                error=f"{type(exc).__name__}: {str(exc)[:1000]}",
            )

    def run_next(self) -> dict[str, Any] | None:
        """Run the oldest queued task, or return None when the queue is empty."""
        queued = self._store.list("queued")
        if not queued:
            return None
        return self.run_task(queued[0]["id"])
