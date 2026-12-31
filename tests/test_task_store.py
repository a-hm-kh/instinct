import pytest

from instinct.core.task_store import TaskStore


def make_store(tmp_path):
    return TaskStore(str(tmp_path / "test.sqlite3"))


def test_enqueue_is_idempotent(tmp_path):
    store = make_store(tmp_path)
    first = store.enqueue("research", {"topic": "markets"}, "research-001")
    second = store.enqueue("research", {"topic": "ignored duplicate"}, "research-001")
    assert first["id"] == second["id"]
    assert second["payload_json"] == first["payload_json"]
    assert len(store.list()) == 1


def test_task_lifecycle_and_audit(tmp_path):
    store = make_store(tmp_path)
    task = store.enqueue("build", {"name": "prototype"}, "build-001")
    running = store.transition(task["id"], "running")
    assert running["attempts"] == 1
    done = store.transition(task["id"], "succeeded", result={"ok": True})
    assert done["status"] == "succeeded"
    assert '"ok": true' in done["result_json"]
    with pytest.raises(ValueError):
        store.transition(task["id"], "queued")


def test_recovery_requeues_interrupted_work(tmp_path):
    store = make_store(tmp_path)
    task = store.enqueue("analysis", {}, "analysis-001", max_attempts=2)
    store.transition(task["id"], "running")
    assert store.recover_interrupted() == 1
    recovered = store.get(task["id"])
    assert recovered["status"] == "queued"
    assert recovered["attempts"] == 1


def test_recovery_fails_exhausted_work(tmp_path):
    store = make_store(tmp_path)
    task = store.enqueue("analysis", {}, "analysis-002", max_attempts=1)
    store.transition(task["id"], "running")
    assert store.recover_interrupted() == 1
    recovered = store.get(task["id"])
    assert recovered["status"] == "failed"


def test_invalid_transition_and_attempt_limit(tmp_path):
    store = make_store(tmp_path)
    task = store.enqueue("analysis", {}, "analysis-003", max_attempts=1)
    with pytest.raises(ValueError):
        store.transition(task["id"], "succeeded")
    store.transition(task["id"], "running")
    store.transition(task["id"], "failed", error="temporary")
    with pytest.raises(ValueError):
        store.transition(task["id"], "running")
