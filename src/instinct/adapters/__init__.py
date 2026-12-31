"""Trusted adapter boundary for Instinct runtime operations.

Only adapters registered by application code are callable. Side-effecting
operations are routed through ExecutionGate; read operations require an
explicit capability grant. This registry is an enforcement point only when
runtime code does not expose or call adapter handlers directly.
"""

from instinct.adapters.registry import AdapterRegistry, AdapterOperation

__all__ = ["AdapterRegistry", "AdapterOperation"]
