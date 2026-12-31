import threading

import pytest

from instinct.policy.execution_gate import ExecutionGate


OWNER_TOKEN = "owner-test-token-with-at-least-32-characters"


def make_gate(tmp_path, grants=None):
    return ExecutionGate(str(tmp_path / "gate.sqlite3"), OWNER_TOKEN,
                         grants or {"agent": {"publish"}})


def test_approved_exact_action_executes_once(tmp_path):
    gate = make_gate(tmp_path)
    payload = {"destination": "site", "content": "hello"}
    request = gate.request("agent", "publish", "web", payload)
    gate.decide(request["id"], "approved", OWNER_TOKEN)
    result = gate.authorize_and_execute(
        "agent", "publish", "web", payload, lambda: "sent", request["id"]
    )
    assert result == "sent"
    assert gate.get(request["id"])["status"] == "consumed"
    with pytest.raises(PermissionError):
        gate.authorize_and_execute(
            "agent", "publish", "web", payload, lambda: "sent-again", request["id"]
        )


@pytest.mark.parametrize("decision", ["pending", "rejected"])
def test_non_approved_request_never_executes(tmp_path, decision):
    gate = make_gate(tmp_path)
    payload = {"content": "hello"}
    request = gate.request("agent", "publish", "web", payload)
    if decision == "rejected":
        gate.decide(request["id"], "rejected", OWNER_TOKEN)
    called = []
    with pytest.raises(PermissionError):
        gate.authorize_and_execute(
            "agent", "publish", "web", payload,
            lambda: called.append(True), request["id"]
        )
    assert called == []


def test_payload_or_adapter_tampering_is_denied(tmp_path):
    gate = make_gate(tmp_path)
    payload = {"amount": 10, "currency": "EUR"}
    request = gate.request("agent", "publish", "web", payload)
    gate.decide(request["id"], "approved", OWNER_TOKEN)
    called = []
    with pytest.raises(PermissionError):
        gate.authorize_and_execute(
            "agent", "publish", "web", {"amount": 1000, "currency": "EUR"},
            lambda: called.append(True), request["id"]
        )
    with pytest.raises(PermissionError):
        gate.authorize_and_execute(
            "agent", "publish", "other-adapter", payload,
            lambda: called.append(True), request["id"]
        )
    assert called == []


def test_missing_capability_and_missing_approval_are_denied(tmp_path):
    gate = make_gate(tmp_path, grants={})
    called = []
    with pytest.raises(PermissionError):
        gate.authorize_and_execute(
            "agent", "publish", "web", {}, lambda: called.append(True)
        )
    assert called == []
    gate = make_gate(tmp_path)
    with pytest.raises(PermissionError):
        gate.authorize_and_execute(
            "agent", "publish", "web", {}, lambda: called.append(True)
        )
    assert called == []


def test_wrong_owner_token_cannot_decide(tmp_path):
    gate = make_gate(tmp_path)
    request = gate.request("agent", "publish", "web", {})
    with pytest.raises(PermissionError):
        gate.decide(request["id"], "approved", "wrong-token")
    assert gate.get(request["id"])["status"] == "pending"


def test_invalid_payload_and_unknown_action_are_rejected(tmp_path):
    gate = make_gate(tmp_path)
    with pytest.raises(ValueError):
        gate.request("agent", "publish", "web", {"bad": float("nan")})
    with pytest.raises(ValueError):
        gate.request("agent", "unknown", "web", {})


def test_concurrent_replay_allows_at_most_one_execution(tmp_path):
    gate = make_gate(tmp_path)
    payload = {"content": "one-time"}
    request = gate.request("agent", "publish", "web", payload)
    gate.decide(request["id"], "approved", OWNER_TOKEN)
    outcomes = []
    lock = threading.Lock()

    def attempt():
        try:
            value = gate.authorize_and_execute(
                "agent", "publish", "web", payload, lambda: "executed", request["id"]
            )
            with lock:
                outcomes.append(value)
        except PermissionError:
            with lock:
                outcomes.append("denied")

    threads = [threading.Thread(target=attempt) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert outcomes.count("executed") == 1
    assert outcomes.count("denied") == 7


def test_audit_records_denial_and_success(tmp_path):
    gate = make_gate(tmp_path)
    payload = {"content": "audit"}
    request = gate.request("agent", "publish", "web", payload)
    with pytest.raises(PermissionError):
        gate.authorize_and_execute(
            "agent", "publish", "web", payload, lambda: None, request["id"]
        )
    gate.decide(request["id"], "approved", OWNER_TOKEN)
    gate.authorize_and_execute(
        "agent", "publish", "web", payload, lambda: "ok", request["id"]
    )
    outcomes = [event["outcome"] for event in gate.audit_events()]
    assert "denied_status" in outcomes
    assert "authorized" in outcomes


def test_approval_cannot_be_used_by_a_different_actor(tmp_path):
    gate = make_gate(tmp_path, grants={
        "agent": {"publish"},
        "other-agent": {"publish"},
    })
    payload = {"content": "private approval"}
    request = gate.request("agent", "publish", "web", payload)
    gate.decide(request["id"], "approved", OWNER_TOKEN)
    called = []
    with pytest.raises(PermissionError, match="different requesting actor"):
        gate.authorize_and_execute(
            "other-agent", "publish", "web", payload,
            lambda: called.append(True), request["id"]
        )
    assert called == []
    assert gate.get(request["id"])["status"] == "approved"
