"""Disabled legacy actor-string execution gate.

Use PrincipalExecutionGate from principal_execution.py. This compatibility
module intentionally fails closed so actor names or owner-token strings can
never authorize an action.
"""
from __future__ import annotations


class ExecutionGate:
    def __init__(self, *args, **kwargs) -> None:
        pass

    @staticmethod
    def _disabled(*args, **kwargs):
        raise PermissionError(
            "legacy actor-string ExecutionGate is disabled; use PrincipalExecutionGate"
        )

    request = _disabled
    get = _disabled
    decide = _disabled
    authorize_and_execute = _disabled
    record_denial = _disabled
    audit_events = _disabled
