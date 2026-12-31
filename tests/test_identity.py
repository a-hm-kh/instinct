import pytest

from instinct.auth.identity import (
    AgentIdentityRegistry,
    Principal,
    issue_owner_principal,
)


def test_principal_cannot_be_forged_through_public_constructor():
    with pytest.raises(PermissionError):
        Principal("owner", "owner", {"owner.approve"}, "session-1")


def test_owner_principal_is_bound_to_session_and_owner_capabilities():
    principal = issue_owner_principal("session-hash")
    assert principal.is_trusted()
    assert principal.kind == "owner"
    assert principal.session_id == "session-hash"
    assert "owner.approve" in principal.capabilities


def test_agent_registry_issues_only_preconfigured_capabilities():
    registry = AgentIdentityRegistry({
        "researcher": {"research.read"},
        "builder": {"project.write", "file.write"},
    })
    researcher = registry.issue("researcher")
    assert researcher.kind == "agent"
    assert researcher.capabilities == frozenset({"research.read"})
    assert registry.is_active(researcher)


def test_agent_cannot_receive_owner_capabilities():
    with pytest.raises(PermissionError):
        AgentIdentityRegistry({"agent": {"owner.approve"}})


def test_unknown_or_revoked_agent_cannot_be_issued():
    registry = AgentIdentityRegistry({"researcher": {"research.read"}})
    with pytest.raises(PermissionError):
        registry.issue("unknown")
    assert registry.revoke("researcher") is True
    assert registry.revoke("researcher") is False
    with pytest.raises(PermissionError):
        registry.issue("researcher")


def test_agent_principal_is_invalid_after_revocation():
    registry = AgentIdentityRegistry({"researcher": {"research.read"}})
    principal = registry.issue("researcher")
    assert registry.is_active(principal)
    registry.revoke("researcher")
    assert not registry.is_active(principal)
