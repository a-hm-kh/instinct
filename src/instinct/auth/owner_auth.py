"""Local owner authentication and revocable session management.

This module deliberately authenticates only the owner. It does not create agent
identities or grant adapter capabilities. Browser-specific CSRF protection must
be added by a future web layer before exposing approval actions over HTTP.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
import time
from pathlib import Path
from typing import Callable

from instinct.auth.identity import Principal, _issue_owner_principal

_PASSWORD_N = 1 << 14
_PASSWORD_R = 8
_PASSWORD_P = 1
_PASSWORD_DKLEN = 32
_MIN_PASSWORD_LENGTH = 12
_SESSION_BYTES = 32


class OwnerAuthError(Exception):
    """Base class for owner authentication failures."""


class OwnerAlreadyInitialized(OwnerAuthError):
    """Raised when an owner account already exists."""


class OwnerNotInitialized(OwnerAuthError):
    """Raised when login is attempted before owner bootstrap."""


class InvalidCredentials(OwnerAuthError):
    """Raised for invalid owner credentials."""


class LoginLocked(OwnerAuthError):
    """Raised while the login lockout window is active."""


class OwnerAuth:
    """Single-owner local authentication backed by SQLite."""

    def __init__(
        self,
        database_path: str | Path,
        session_ttl_seconds: int = 12 * 60 * 60,
        max_failed_attempts: int = 5,
        lockout_seconds: int = 5 * 60,
        clock: Callable[[], float] = time.time,
    ) -> None:
        if session_ttl_seconds < 60:
            raise ValueError("session_ttl_seconds must be at least 60")
        if max_failed_attempts < 1 or lockout_seconds < 1:
            raise ValueError("lockout settings must be positive")
        self.database_path = Path(database_path)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self.session_ttl_seconds = session_ttl_seconds
        self.max_failed_attempts = max_failed_attempts
        self.lockout_seconds = lockout_seconds
        self._clock = clock
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.database_path, timeout=30, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 30000")
        return conn

    def _initialize(self) -> None:
        with self._connect() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS owner_account (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    password_salt BLOB NOT NULL,
                    password_hash BLOB NOT NULL,
                    password_n INTEGER NOT NULL,
                    password_r INTEGER NOT NULL,
                    password_p INTEGER NOT NULL,
                    failed_attempts INTEGER NOT NULL DEFAULT 0,
                    locked_until REAL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS owner_sessions (
                    token_hash TEXT PRIMARY KEY,
                    created_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    revoked_at REAL
                )
            """)

    @staticmethod
    def _validate_password(password: str) -> None:
        if not isinstance(password, str) or len(password) < _MIN_PASSWORD_LENGTH:
            raise ValueError("owner password must contain at least 12 characters")
        if len(password) > 1024:
            raise ValueError("owner password is too long")

    @staticmethod
    def _derive(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
        return hashlib.scrypt(
            password.encode("utf-8"), salt=salt, n=n, r=r, p=p,
            dklen=_PASSWORD_DKLEN, maxmem=64 * 1024 * 1024,
        )

    def bootstrap(self, password: str) -> None:
        """Create the owner once. There is intentionally no agent bootstrap path."""
        self._validate_password(password)
        salt = secrets.token_bytes(16)
        digest = self._derive(password, salt, _PASSWORD_N, _PASSWORD_R, _PASSWORD_P)
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if conn.execute("SELECT 1 FROM owner_account WHERE id=1").fetchone():
                conn.rollback()
                raise OwnerAlreadyInitialized("owner account is already initialized")
            conn.execute(
                "INSERT INTO owner_account "
                "(id,password_salt,password_hash,password_n,password_r,password_p) "
                "VALUES (1,?,?,?,?,?)",
                (salt, digest, _PASSWORD_N, _PASSWORD_R, _PASSWORD_P),
            )
            conn.commit()

    def login(self, password: str) -> str:
        """Verify the owner password and return a one-time bearer session token."""
        if not isinstance(password, str) or len(password) > 1024:
            raise InvalidCredentials("invalid owner credentials")
        now = self._clock()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            account = conn.execute(
                "SELECT * FROM owner_account WHERE id=1"
            ).fetchone()
            if account is None:
                conn.rollback()
                raise OwnerNotInitialized("owner account is not initialized")
            if account["locked_until"] is not None and account["locked_until"] > now:
                conn.rollback()
                raise LoginLocked("owner login is temporarily locked")

            candidate = self._derive(
                password, account["password_salt"], account["password_n"],
                account["password_r"], account["password_p"],
            )
            if not hmac.compare_digest(candidate, account["password_hash"]):
                attempts = account["failed_attempts"] + 1
                locked_until = (
                    now + self.lockout_seconds
                    if attempts >= self.max_failed_attempts else None
                )
                conn.execute(
                    "UPDATE owner_account SET failed_attempts=?,locked_until=? WHERE id=1",
                    (attempts, locked_until),
                )
                conn.commit()
                raise InvalidCredentials("invalid owner credentials")

            conn.execute(
                "UPDATE owner_account SET failed_attempts=0,locked_until=NULL WHERE id=1"
            )
            raw_token = secrets.token_urlsafe(_SESSION_BYTES)
            token_hash = hashlib.sha256(raw_token.encode("ascii")).hexdigest()
            conn.execute(
                "INSERT INTO owner_sessions(token_hash,created_at,expires_at) VALUES (?,?,?)",
                (token_hash, now, now + self.session_ttl_seconds),
            )
            conn.commit()
            return raw_token

    def authenticate(self, token: str) -> str | None:
        """Return the trusted owner principal for a live session, else None."""
        if not isinstance(token, str) or not token or len(token) > 256:
            return None
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        now = self._clock()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT expires_at,revoked_at FROM owner_sessions WHERE token_hash=?",
                (token_hash,),
            ).fetchone()
        if row is None or row["revoked_at"] is not None or row["expires_at"] <= now:
            return None
        return "owner"

    def authenticate_principal(self, token: str) -> Principal | None:
        """Return a session-bound trusted principal for a live owner session."""
        if not isinstance(token, str) or not token or len(token) > 256:
            return None
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        now = self._clock()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT expires_at,revoked_at FROM owner_sessions WHERE token_hash=?",
                (token_hash,),
            ).fetchone()
        if row is None or row["revoked_at"] is not None or row["expires_at"] <= now:
            return None
        return _issue_owner_principal(token_hash)

    def is_principal_active(self, principal: Principal) -> bool:
        """Revalidate an owner principal against the current session database."""
        if (not isinstance(principal, Principal) or not principal.is_trusted()
                or principal.kind != "owner" or not principal.session_id):
            return False
        with self._connect() as conn:
            row = conn.execute(
                "SELECT expires_at,revoked_at FROM owner_sessions WHERE token_hash=?",
                (principal.session_id,),
            ).fetchone()
        return bool(row and row["revoked_at"] is None and row["expires_at"] > self._clock())

    def revoke(self, token: str) -> bool:
        """Revoke one session. The raw token is never stored."""
        if not isinstance(token, str) or not token or len(token) > 256:
            return False
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        with self._connect() as conn:
            cursor = conn.execute(
                "UPDATE owner_sessions SET revoked_at=? "
                "WHERE token_hash=? AND revoked_at IS NULL",
                (self._clock(), token_hash),
            )
            return cursor.rowcount == 1

    def revoke_all(self) -> int:
        """Revoke every currently active owner session."""
        with self._connect() as conn:
            cursor = conn.execute(
                "UPDATE owner_sessions SET revoked_at=? "
                "WHERE revoked_at IS NULL AND expires_at>?",
                (self._clock(), self._clock()),
            )
            return cursor.rowcount
