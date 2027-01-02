import pytest

from instinct.core.task_runner import TaskRoute, TaskRunner
from instinct.core.task_store import TaskStore
from instinct.runtime.security import build_security_runtime
from instinct.adapters.principal_registry import PrincipalAdapterOperation


OWNER_PASSWORD = "a-strong-owner-password-2026"


def setup(tmp_path):
    db = tmp_path / "instinct.sqlite3"
    runtime = build_security_runtime(
        db, {"researcher": {"research"}, "publisher": {"publish"}}
    )
    store = TaskStore(str(db))
    runner = TaskRunner(store, runtime.adapters, runtime.agent_identities)
    return runtime, store, runner


def test_runner_dispatches_read_only_task_and_persists_result(tmp_path):
    runtime, store, runner = setup(tmp_path)
    called = []
    runtime.adapters.register(PrincipalAdapterOperation(
        "market", "inspect",
        lambda payload: called.append(payload.copy()) or {"signals": 3},
        False, "research",
    ))
    runner.register_route(TaskRoute("market_research", "researcher", "market", "inspect"))
    task = store.enqueue("market_research", {"sector": "retail"}, "market-001")

    result = runner.run_task(task["id"])

    assert result["status"] == "succeeded"
    assert result["attempts"] == 1
    assert '"signals": 3' in result["result_json"]
    assert called == [{"sector": "retail"}]


def test_runner_marks_unregistered_route_failed_instead_of_blocking_queue(tmp_path):
    _, store, runner = setup(tmp_path)
    task = store.enqueue("unknown", {}, "unknown-001")
    result = runner.run_task(task["id"])
    assert result["status"] == "failed"
    assert "no trusted execution route" in result["error"]


def test_runner_rejects_revoked_agent_without_calling_handler(tmp_path):
    runtime, store, runner = setup(tmp_path)
    called = []
    runtime.adapters.register(PrincipalAdapterOperation(
        "market", "inspect", lambda payload: called.append(True) or {},
        False, "research",
    ))
    runner.register_route(TaskRoute("market_research", "researcher", "market", "inspect"))
    task = store.enqueue("market_research", {}, "market-002")
    runtime.revoke_agent("researcher")

    result = runner.run_task(task["id"])

    assert result["status"] == "failed"
    assert "PermissionError" in result["error"]
    assert called == []


def test_consumed_approval_prevents_replaying_uncertain_side_effect(tmp_path):
    runtime, store, runner = setup(tmp_path)
    runtime.owner_auth.bootstrap(OWNER_PASSWORD)
    owner = runtime.authenticate_owner(runtime.owner_auth.login(OWNER_PASSWORD))
    called = []

    def publish(payload):
        called.append(payload.copy())
        if len(called) == 1:
            raise RuntimeError("simulated crash after remote acceptance")
        return {"published": True}

    runtime.adapters.register(PrincipalAdapterOperation(
        "web", "publish", publish, True, "publish", "publish",
    ))
    runner.register_route(TaskRoute("publish", "publisher", "web", "publish"))
    agent = runtime.issue_agent("publisher")
    payload = {"destination": "channel", "content": "hello"}
    approval = runtime.execution_gate.request(agent, "publish", "web", payload)
    runtime.execution_gate.decide(approval["id"], "approved", owner)
    task = store.enqueue(
        "publish", {**payload, "_approval_id": approval["id"]}, "publish-001",
        max_attempts=2,
    )

    first = runner.run_task(task["id"])
    assert first["status"] == "failed"
    assert len(called) == 1

    # An explicit retry is possible, but the consumed approval cannot authorize
    # a second handler call. A new owner-approved task is required.
    store.transition(task["id"], "queued")
    second = runner.run_task(task["id"])
    assert second["status"] == "failed"
    assert len(called) == 1


def test_run_next_processes_oldest_queued_task(tmp_path):
    runtime, store, runner = setup(tmp_path)
    runtime.adapters.register(PrincipalAdapterOperation(
        "market", "inspect", lambda payload: {"ok": True}, False, "research",
    ))
    runner.register_route(TaskRoute("market_research", "researcher", "market", "inspect"))
    first = store.enqueue("market_research", {"n": 1}, "market-003")
    store.enqueue("market_research", {"n": 2}, "market-004")

    result = runner.run_next()

    assert result["id"] == first["id"]
    assert result["status"] == "succeeded"
