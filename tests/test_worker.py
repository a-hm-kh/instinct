import threading

import pytest

from instinct.core.task_runner import TaskRoute, TaskRunner
from instinct.core.task_store import TaskStore
from instinct.core.worker import WorkerLoop
from instinct.runtime.security import build_security_runtime
from instinct.adapters.principal_registry import PrincipalAdapterOperation


def setup(tmp_path, poll_interval=0.01):
    db = tmp_path / "worker.sqlite3"
    runtime = build_security_runtime(db, {"researcher": {"research"}})
    store = TaskStore(str(db))
    runner = TaskRunner(store, runtime.adapters, runtime.agent_identities)
    runtime.adapters.register(PrincipalAdapterOperation(
        "market", "inspect", lambda payload: {"seen": payload["n"]},
        False, "research",
    ))
    runner.register_route(TaskRoute(
        "market_research", "researcher", "market", "inspect"
    ))
    worker = WorkerLoop(store, runner, poll_interval_seconds=poll_interval)
    return store, worker


def test_worker_recovers_interrupted_task_once_on_start(tmp_path):
    store, worker = setup(tmp_path)
    task = store.enqueue("market_research", {"n": 1}, "worker-001")
    store.transition(task["id"], "running")

    assert worker.start() == 1
    assert worker.start() == 0
    result = worker.run_once()

    assert result["status"] == "succeeded"
    assert result["attempts"] == 2


def test_worker_requires_start_before_single_poll(tmp_path):
    _, worker = setup(tmp_path)
    with pytest.raises(RuntimeError):
        worker.run_once()


def test_worker_rejects_non_positive_poll_interval(tmp_path):
    store, _ = setup(tmp_path)
    runtime = build_security_runtime(
        tmp_path / "other.sqlite3", {"researcher": {"research"}}
    )
    runner = TaskRunner(store, runtime.adapters, runtime.agent_identities)
    with pytest.raises(ValueError):
        WorkerLoop(store, runner, poll_interval_seconds=0)


def test_worker_run_forever_stops_when_event_is_set(tmp_path):
    _, worker = setup(tmp_path)
    stop = threading.Event()
    stop.set()

    worker.run_forever(stop)

    assert worker.started is False
    worker.stop()
    assert worker.started is False


def test_worker_does_not_poll_when_stopped_event_is_set(tmp_path):
    store, worker = setup(tmp_path)
    task = store.enqueue("market_research", {"n": 7}, "worker-002")
    stop = threading.Event()
    stop.set()

    worker.run_forever(stop)

    assert store.get(task["id"])["status"] == "queued"


def test_worker_stop_wakes_idle_loop_promptly(tmp_path):
    _, worker = setup(tmp_path, poll_interval=30)
    worker.start()
    thread = threading.Thread(target=worker.run_forever)
    thread.start()
    worker.stop()
    thread.join(timeout=1)
    assert not thread.is_alive()
    assert worker.started is False


def test_worker_resets_lifecycle_state_when_runner_raises(tmp_path):
    _, worker = setup(tmp_path)

    class BrokenRunner:
        def run_next(self):
            raise RuntimeError("simulated worker failure")

    worker._runner = BrokenRunner()
    with pytest.raises(RuntimeError, match="simulated worker failure"):
        worker.run_forever()

    assert worker.started is False
