import pytest

from instinct.adapters.principal_registry import PrincipalAdapterOperation
from instinct.runtime.security import build_security_runtime


OWNER_PASSWORD = "a-strong-owner-password-2026"


def make_runtime(tmp_path):
    return build_security_runtime(
        tmp_path / "runtime" / "instinct.sqlite3",
        {"publisher": {"publish"}, "researcher": {"research"}},
    )


def test_runtime_composes_owner_agent_approval_and_adapter(tmp_path):
    runtime = make_runtime(tmp_path)
    runtime.owner_auth.bootstrap(OWNER_PASSWORD)
    owner_token = runtime.owner_auth.login(OWNER_PASSWORD)
    owner = runtime.authenticate_owner(owner_token)
    agent = runtime.issue_agent("publisher")

    called = []
    runtime.adapters.register(PrincipalAdapterOperation(
        "web", "publish", lambda payload: called.append(payload.copy()) or "published",
        True, "publish", "publish",
    ))
    payload = {"destination": "test", "content": "hello"}
    approval = runtime.execution_gate.request(agent, "publish", "web", payload)
    runtime.execution_gate.decide(approval["id"], "approved", owner)

    assert runtime.adapters.invoke(
        agent, "web", "publish", payload, approval["id"]
    ) == "published"
    assert called == [payload]


def test_runtime_rejects_revoked_owner_session(tmp_path):
    runtime = make_runtime(tmp_path)
    runtime.owner_auth.bootstrap(OWNER_PASSWORD)
    token = runtime.owner_auth.login(OWNER_PASSWORD)
    owner = runtime.authenticate_owner(token)
    agent = runtime.issue_agent("publisher")
    approval = runtime.execution_gate.request(agent, "publish", "web", {})
    assert runtime.owner_auth.revoke(token)
    with pytest.raises(PermissionError):
        runtime.execution_gate.decide(approval["id"], "approved", owner)


def test_runtime_rejects_revoked_agent_before_adapter_call(tmp_path):
    runtime = make_runtime(tmp_path)
    agent = runtime.issue_agent("researcher")
    called = []
    runtime.adapters.register(PrincipalAdapterOperation(
        "search", "query", lambda payload: called.append(True), False, "research",
    ))
    assert runtime.revoke_agent("researcher")
    with pytest.raises(PermissionError):
        runtime.adapters.invoke(agent, "search", "query", {})
    assert called == []


def test_runtime_requires_trusted_startup_grants(tmp_path):
    with pytest.raises(PermissionError):
        build_security_runtime(
            tmp_path / "bad.sqlite3", {"agent": {"owner.approve"}}
        )
