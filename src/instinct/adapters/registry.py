"""Disabled legacy actor-string adapter registry.

Use PrincipalAdapterRegistry from principal_registry.py. The compatibility
class remains importable but cannot register or invoke operations.
"""
from __future__ import annotations


class AdapterOperation:
    def __init__(self, *args, **kwargs) -> None:
        raise PermissionError(
            "legacy AdapterOperation is disabled; use PrincipalAdapterOperation"
        )


class AdapterRegistry:
    def __init__(self, *args, **kwargs) -> None:
        raise PermissionError(
            "legacy actor-string AdapterRegistry is disabled; use PrincipalAdapterRegistry"
        )
