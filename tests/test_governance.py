import pytest

from instinct.memory.store import MemoryStore
from instinct.policy.approvals import ApprovalStore
from instinct.audit.log import AuditLog


def test_memory_add_search_and_archive(tmp_path):
    store = MemoryStore(str(tmp_path / "shared.db"))
    item = store.add("lesson", "pricing test", "Do not infer profit from revenue",
                     source="owner note", confidence=0.95)
    assert store.search("infer profit")[0]["id"] == item["id"]
    assert store.set_status(item["id"], "archived")["status"] == "archived"
    assert store.search("infer profit") == []


def test_memory_rejects_invalid_confidence_and_empty_content(tmp_path):
    store = MemoryStore(str(tmp_path / "shared.db"))
    with pytest.raises(ValueError):
        store.add("lesson", "subject", "content", confidence=1.1)
    with pytest.raises(ValueError):
        store.add("lesson", " ", "content")


def test_memory_unknown_status_rejected(tmp_path):
    store = MemoryStore(str(tmp_path / "shared.db"))
    item = store.add("lesson", "subject", "content")
    with pytest.raises(ValueError):
        store.set_status(item["id"], "deleted")


def test_approval_is_pending_until_decided(tmp_path):
    store = ApprovalStore(str(tmp_path / "shared.db"))
    item = store.request("spend_money", "Purchase hosting", {"amount": 10}, "agent.finance")
    assert item["status"] == "pending"
    assert not store.is_approved(item["id"])
    approved = store.decide(item["id"], "approved", "owner", "Approved for this test")
    assert approved["status"] == "approved"
    assert store.is_approved(item["id"])


def test_approval_cannot_be_decided_twice(tmp_path):
    store = ApprovalStore(str(tmp_path / "shared.db"))
    item = store.request("contract", "Accept terms", {}, "agent")
    store.decide(item["id"], "rejected", "owner")
    with pytest.raises(ValueError):
        store.decide(item["id"], "approved", "owner")


def test_approval_unknown_and_invalid_decision(tmp_path):
    store = ApprovalStore(str(tmp_path / "shared.db"))
    with pytest.raises(KeyError):
        store.decide("missing", "approved", "owner")
    item = store.request("publish", "Publish page", {}, "agent")
    with pytest.raises(ValueError):
        store.decide(item["id"], "maybe", "owner")


def test_audit_log_is_append_only_api(tmp_path):
    log = AuditLog(str(tmp_path / "shared.db"))
    event_id = log.record("owner", "approval.granted", "approval", "a-1", {"reason": "reviewed"})
    events = log.list("approval")
    assert events[0]["id"] == event_id
    assert events[0]["actor"] == "owner"
    assert '"reason": "reviewed"' in events[0]["details_json"]


def test_audit_requires_actor_and_action(tmp_path):
    log = AuditLog(str(tmp_path / "shared.db"))
    with pytest.raises(ValueError):
        log.record("", "run", "task")
