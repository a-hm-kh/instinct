import pytest

from instinct.adapters.registry import AdapterOperation, AdapterRegistry
from instinct.policy.execution_gate import ExecutionGate


OWNER_TOKEN = "owner-token-that-is-at-least-thirty-two-characters"


def make_registry(tmp_path, read_grants=None, action_grants=None):
    gate = ExecutionGate(
        str(tmp_path / "adapter.sqlite3"), OWNER_TOKEN,
        action_grants or {"agent": {"publish"}},
    )
    registry = AdapterRegistry(gate, read_grants or {"agent": {"research"}})
    return gate, registry


def test_read_operation_requires_explicit_capability(tmp_path):
    _, registry = make_registry(tmp_path)
    registry.register(AdapterOperation(
        "search", "query", lambda payload: {"items": [payload["q"]]},
        False, "research",
    ))
    assert registry.invoke("agent", "search", "query", {"q": "market"}) == {
        "items": ["market"]
    }
    with pytest.raises(PermissionError):
        registry.invoke("guest", "search", "query", {"q": "market"})


def test_side_effect_operation_requires_approval_and_uses_gate(tmp_path):
    gate, registry = make_registry(tmp_path)
    called = []
    registry.register(AdapterOperation(
        "publisher", "publish", lambda payload: called.append(payload.copy()) or "ok",
        True, "publish", "publish",
    ))
    payload = {"channel": "demo", "text": "hello"}
    with pytest.raises(PermissionError):
        registry.invoke("agent", "publisher", "publish", payload)
    assert called == []

    approval = gate.request("agent", "publish", "publisher", payload)
    gate.decide(approval["id"], "approved", OWNER_TOKEN)
    assert registry.invoke(
        "agent", "publisher", "publish", payload, approval["id"]
    ) == "ok"
    assert called == [payload]


def test_unknown_operation_and_duplicate_registration_are_denied(tmp_path):
    _, registry = make_registry(tmp_path)
    declaration = AdapterOperation(
        "files", "read", lambda payload: payload, False, "research"
    )
    registry.register(declaration)
    with pytest.raises(ValueError):
        registry.register(declaration)
    with pytest.raises(PermissionError):
        registry.invoke("agent", "files", "delete", {})


def test_invalid_side_effect_classification_is_rejected(tmp_path):
    with pytest.raises(ValueError):
        AdapterOperation(
            "publisher", "publish", lambda payload: None,
            True, "research", "publish",
        )
    with pytest.raises(ValueError):
        AdapterOperation(
            "search", "query", lambda payload: None,
            False, "research", "publish",
        )


def test_handler_is_not_called_when_approval_payload_changes(tmp_path):
    gate, registry = make_registry(tmp_path)
    called = []
    registry.register(AdapterOperation(
        "publisher", "publish", lambda payload: called.append(payload),
        True, "publish", "publish",
    ))
    approved_payload = {"text": "approved"}
    approval = gate.request("agent", "publish", "publisher", approved_payload)
    gate.decide(approval["id"], "approved", OWNER_TOKEN)
    with pytest.raises(PermissionError):
        registry.invoke(
            "agent", "publisher", "publish", {"text": "altered"}, approval["id"]
        )
    assert called == []
