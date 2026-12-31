"""Disabled standalone string-identity approval store.

Approvals must be created and consumed only by PrincipalExecutionGate, which
binds them to a trusted agent principal, exact action, adapter, and payload.
"""
from __future__ import annotations


class ApprovalStore:
    def __init__(self, *args, **kwargs) -> None:
        raise PermissionError(
            "standalone ApprovalStore is disabled; use PrincipalExecutionGate"
        )
