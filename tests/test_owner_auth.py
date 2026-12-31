import pytest

from instinct.auth.owner_auth import (
    InvalidCredentials,
    LoginLocked,
    OwnerAlreadyInitialized,
    OwnerAuth,
    OwnerNotInitialized,
)


PASSWORD = "a-long-owner-passphrase-2026"


def test_bootstrap_is_one_time_and_password_is_not_stored(tmp_path):
    path = tmp_path / "auth.sqlite3"
    auth = OwnerAuth(path)
    with pytest.raises(ValueError):
        auth.bootstrap("short")
    auth.bootstrap(PASSWORD)
    with pytest.raises(OwnerAlreadyInitialized):
        auth.bootstrap(PASSWORD)

    import sqlite3
    with sqlite3.connect(path) as conn:
        row = conn.execute(
            "SELECT password_salt,password_hash FROM owner_account"
        ).fetchone()
    assert PASSWORD.encode() not in row[0]
    assert PASSWORD.encode() not in row[1]
    assert row[0] != row[1]


def test_login_before_bootstrap_is_rejected(tmp_path):
    auth = OwnerAuth(tmp_path / "auth.sqlite3")
    with pytest.raises(OwnerNotInitialized):
        auth.login(PASSWORD)


def test_successful_login_returns_live_owner_session(tmp_path):
    auth = OwnerAuth(tmp_path / "auth.sqlite3")
    auth.bootstrap(PASSWORD)
    token = auth.login(PASSWORD)
    assert auth.authenticate(token) == "owner"


def test_wrong_password_is_rejected(tmp_path):
    auth = OwnerAuth(tmp_path / "auth.sqlite3")
    auth.bootstrap(PASSWORD)
    with pytest.raises(InvalidCredentials):
        auth.login("incorrect-owner-passphrase")


def test_session_revocation_is_immediate_and_idempotent(tmp_path):
    auth = OwnerAuth(tmp_path / "auth.sqlite3")
    auth.bootstrap(PASSWORD)
    token = auth.login(PASSWORD)
    assert auth.revoke(token) is True
    assert auth.authenticate(token) is None
    assert auth.revoke(token) is False


def test_session_expires(tmp_path):
    now = [1000.0]
    auth = OwnerAuth(
        tmp_path / "auth.sqlite3", session_ttl_seconds=60, clock=lambda: now[0]
    )
    auth.bootstrap(PASSWORD)
    token = auth.login(PASSWORD)
    assert auth.authenticate(token) == "owner"
    now[0] += 61
    assert auth.authenticate(token) is None


def test_failed_login_lockout_persists_until_window_expires(tmp_path):
    now = [1000.0]
    auth = OwnerAuth(
        tmp_path / "auth.sqlite3", max_failed_attempts=2,
        lockout_seconds=30, clock=lambda: now[0],
    )
    auth.bootstrap(PASSWORD)
    for _ in range(2):
        with pytest.raises(InvalidCredentials):
            auth.login("wrong-password-value")
    with pytest.raises(LoginLocked):
        auth.login(PASSWORD)
    now[0] += 31
    token = auth.login(PASSWORD)
    assert auth.authenticate(token) == "owner"


def test_revoke_all_invalidates_all_active_sessions(tmp_path):
    auth = OwnerAuth(tmp_path / "auth.sqlite3")
    auth.bootstrap(PASSWORD)
    tokens = [auth.login(PASSWORD) for _ in range(3)]
    assert auth.revoke_all() == 3
    assert all(auth.authenticate(token) is None for token in tokens)


def test_malformed_session_tokens_fail_closed(tmp_path):
    auth = OwnerAuth(tmp_path / "auth.sqlite3")
    assert auth.authenticate("") is None
    assert auth.authenticate("x" * 300) is None
    assert auth.revoke("x" * 300) is False


def test_oversized_login_input_fails_closed(tmp_path):
    auth = OwnerAuth(tmp_path / "auth.sqlite3")
    auth.bootstrap(PASSWORD)
    with pytest.raises(InvalidCredentials):
        auth.login("x" * 1025)


def test_authenticated_owner_principal_is_bound_to_session(tmp_path):
    auth = OwnerAuth(tmp_path / "auth.sqlite3")
    auth.bootstrap(PASSWORD)
    token = auth.login(PASSWORD)
    principal = auth.authenticate_principal(token)
    assert principal is not None
    assert principal.is_trusted()
    assert principal.kind == "owner"
    assert principal.session_id
    assert "owner.approve" in principal.capabilities


def test_owner_principal_is_invalid_after_session_revocation(tmp_path):
    auth = OwnerAuth(tmp_path / "auth.sqlite3")
    auth.bootstrap(PASSWORD)
    token = auth.login(PASSWORD)
    principal = auth.authenticate_principal(token)
    assert principal is not None
    assert auth.is_principal_active(principal)
    assert auth.revoke(token)
    assert auth.authenticate_principal(token) is None
    assert not auth.is_principal_active(principal)
