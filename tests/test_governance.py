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


def test_legacy_approval_store_is_disabled():
    with pytest.raises(PermissionError, match="disabled"):
        ApprovalStore(":memory:")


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
