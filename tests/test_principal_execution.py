import pytest

from instinct.adapters.principal_registry import (
    PrincipalAdapterOperation, PrincipalAdapterRegistry,
)
from instinct.auth.identity import AgentIdentityRegistry, Principal
from instinct.auth.owner_auth import OwnerAuth
from instinct.policy.principal_execution import PrincipalExecutionGate


def setup(tmp_path):
    owner_auth = OwnerAuth(tmp_path / "owner.sqlite3")
    owner_auth.bootstrap("correct-horse-battery-staple")
    owner_token = owner_auth.login("correct-horse-battery-staple")
    owner = owner_auth.authenticate_principal(owner_token)
    agents = AgentIdentityRegistry({
        "agent-a": {"publish", "research"},
        "agent-b": {"publish"},
    })
    gate = PrincipalExecutionGate(str(tmp_path / "gate.sqlite3"), owner_auth, agents)
    registry = PrincipalAdapterRegistry(gate, agents)
    return owner_auth, owner_token, owner, agents, gate, registry


def test_principal_gate_requires_agent_and_owner_principals(tmp_path):
    _, _, owner, agents, gate, _ = setup(tmp_path)
    agent = agents.issue("agent-a")
    request = gate.request(agent, "publish", "web", {"text": "hello"})
    with pytest.raises(PermissionError):
        gate.decide(request["id"], "approved", agent)
    with pytest.raises(PermissionError):
        gate.request("agent-a", "publish", "web", {"text": "hello"})
    gate.decide(request["id"], "approved", owner)
    assert gate.get(request["id"])["status"] == "approved"


def test_revoked_owner_session_cannot_approve(tmp_path):
    owner_auth, token, owner, agents, gate, _ = setup(tmp_path)
    agent = agents.issue("agent-a")
    request = gate.request(agent, "publish", "web", {})
    assert owner_auth.revoke(token)
    with pytest.raises(PermissionError):
        gate.decide(request["id"], "approved", owner)
    assert gate.get(request["id"])["status"] == "pending"


def test_revoked_agent_cannot_request_or_execute(tmp_path):
    _, _, owner, agents, gate, _ = setup(tmp_path)
    agent = agents.issue("agent-a")
    request = gate.request(agent, "publish", "web", {})
    gate.decide(request["id"], "approved", owner)
    assert agents.revoke("agent-a")
    called = []
    with pytest.raises(PermissionError):
        gate.authorize_and_execute(
            agent, "publish", "web", {}, lambda: called.append(True), request["id"]
        )
    with pytest.raises(PermissionError):
        gate.request(agent, "publish", "web", {})
    assert called == []


def test_forged_principal_and_string_actor_are_rejected(tmp_path):
    _, _, _, agents, gate, registry = setup(tmp_path)
    with pytest.raises(PermissionError):
        Principal("agent-a", "agent", {"publish"}, None)
    with pytest.raises(PermissionError):
        gate.request("agent-a", "publish", "web", {})
    registry.register(PrincipalAdapterOperation(
        "web", "publish", lambda payload: "sent", True, "publish", "publish"
    ))
    with pytest.raises(PermissionError):
        registry.invoke("agent-a", "web", "publish", {})


def test_exact_payload_and_requester_binding(tmp_path):
    _, _, owner, agents, gate, _ = setup(tmp_path)
    agent = agents.issue("agent-a")
    other = agents.issue("agent-b")
    payload = {"text": "approved"}
    request = gate.request(agent, "publish", "web", payload)
    gate.decide(request["id"], "approved", owner)
    called = []
    with pytest.raises(PermissionError):
        gate.authorize_and_execute(
            agent, "publish", "web", {"text": "changed"},
            lambda: called.append(True), request["id"],
        )
    with pytest.raises(PermissionError):
        gate.authorize_and_execute(
            other, "publish", "web", payload,
            lambda: called.append(True), request["id"],
        )
    assert called == []


def test_adapter_registry_enforces_capability_and_approval(tmp_path):
    _, _, owner, agents, gate, registry = setup(tmp_path)
    agent = agents.issue("agent-a")
    called = []
    registry.register(PrincipalAdapterOperation(
        "web", "publish", lambda payload: called.append(payload.copy()) or "ok",
        True, "publish", "publish",
    ))
    payload = {"text": "hello"}
    with pytest.raises(PermissionError):
        registry.invoke(agent, "web", "publish", payload)
    request = gate.request(agent, "publish", "web", payload)
    gate.decide(request["id"], "approved", owner)
    assert registry.invoke(agent, "web", "publish", payload, request["id"]) == "ok"
    assert called == [payload]


def test_agent_cannot_receive_owner_capabilities(tmp_path):
    with pytest.raises(PermissionError):
        AgentIdentityRegistry({"bad-agent": {"owner.approve"}})


def test_concurrent_replay_executes_at_most_once(tmp_path):
    import threading

    _, _, owner, agents, gate, _ = setup(tmp_path)
    agent = agents.issue("agent-a")
    payload = {"text": "once"}
    request = gate.request(agent, "publish", "web", payload)
    gate.decide(request["id"], "approved", owner)
    outcomes = []
    lock = threading.Lock()

    def attempt():
        try:
            result = gate.authorize_and_execute(
                agent, "publish", "web", payload, lambda: "executed", request["id"]
            )
        except PermissionError:
            result = "denied"
        with lock:
            outcomes.append(result)

    threads = [threading.Thread(target=attempt) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert outcomes.count("executed") == 1
    assert outcomes.count("denied") == 7
