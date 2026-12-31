import pytest

from instinct.projects.venture_store import VentureStore


def make_store(tmp_path):
    return VentureStore(str(tmp_path / "ventures.sqlite3"))


def test_create_and_list_venture(tmp_path):
    store = make_store(tmp_path)
    venture = store.create("Local market research", "Test opportunity")
    assert venture["stage"] == "discovered"
    assert store.get(venture["id"])["name"] == "Local market research"
    assert len(store.list(stage="discovered")) == 1


def test_valid_stage_progression(tmp_path):
    store = make_store(tmp_path)
    venture = store.create("Test")
    for stage in ("researching", "validated_for_experiment", "building", "testing",
                  "launch_validation", "revenue_generating", "stable_profitable"):
        venture = store.transition(venture["id"], stage)
    assert venture["stage"] == "stable_profitable"


def test_invalid_transition_rejected(tmp_path):
    store = make_store(tmp_path)
    venture = store.create("Test")
    with pytest.raises(ValueError):
        store.transition(venture["id"], "stable_profitable")


def test_closing_requires_reason(tmp_path):
    store = make_store(tmp_path)
    venture = store.create("Test")
    with pytest.raises(ValueError):
        store.transition(venture["id"], "closed")
    closed = store.transition(venture["id"], "closed", "Demand could not be validated")
    assert closed["closed_reason"] == "Demand could not be validated"


def test_evidence_is_persisted(tmp_path):
    store = make_store(tmp_path)
    venture = store.create("Test")
    evidence_id = store.add_evidence(
        venture["id"], "customer_interview", "Three target users confirmed the pain",
        source="Interview notes", verified=True
    )
    evidence = store.evidence(venture["id"])
    assert evidence[0]["id"] == evidence_id
    assert evidence[0]["verified"] == 1


def test_unknown_venture_raises_key_error(tmp_path):
    store = make_store(tmp_path)
    with pytest.raises(KeyError):
        store.add_evidence("missing", "source", "description")


def test_venture_registry_shares_database_with_task_store(tmp_path):
    from instinct.core.task_store import TaskStore

    database = str(tmp_path / "shared.sqlite3")
    tasks = TaskStore(database)
    ventures = VentureStore(database)
    task = tasks.enqueue("venture.research", {"venture": "x"}, "venture-x-research")
    venture = ventures.create("Shared database venture")
    assert tasks.get(task["id"])["status"] == "queued"
    assert ventures.get(venture["id"])["stage"] == "discovered"
