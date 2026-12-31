import pytest

from instinct.adapters.registry import AdapterOperation, AdapterRegistry


def test_legacy_adapter_registry_cannot_be_constructed(tmp_path):
    with pytest.raises(PermissionError, match="disabled"):
        AdapterRegistry(None, {"agent": {"research"}})


def test_legacy_adapter_operation_cannot_be_registered():
    with pytest.raises(PermissionError, match="disabled"):
        AdapterOperation("web", "publish", lambda payload: None,
                         True, "publish", "publish")
