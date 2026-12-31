import pytest

from instinct.policy.execution_gate import ExecutionGate


def test_legacy_execution_gate_fails_closed(tmp_path):
    gate = ExecutionGate(str(tmp_path / "legacy.sqlite3"), "x" * 40,
                         {"agent": {"publish"}})
    with pytest.raises(PermissionError, match="disabled"):
        gate.request("agent", "publish", "web", {})
    with pytest.raises(PermissionError, match="disabled"):
        gate.decide("approval", "approved", "x" * 40)
    with pytest.raises(PermissionError, match="disabled"):
        gate.authorize_and_execute(
            "agent", "publish", "web", {}, lambda: pytest.fail("must not execute")
        )
