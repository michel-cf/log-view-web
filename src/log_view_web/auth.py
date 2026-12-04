from contextlib import closing, contextmanager
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import secrets
import sqlite3
import time
from types import MappingProxyType
from typing import Iterator, Mapping

from flask import Flask
import yaml

from .config import ConfigurationError, _ConfigLoader
from .passwords import hash_password, password_parts


COOKIE_NAME = "log_view_session"
SESSION_SECONDS = 8 * 60 * 60


class AuthenticationError(RuntimeError):
    pass


def load_users(path: Path) -> Mapping[str, str]:
    try:
        data = yaml.load(path.read_text(encoding="utf-8-sig"), Loader=_ConfigLoader)
    except (OSError, UnicodeError, yaml.YAMLError, ConfigurationError) as error:
        raise ConfigurationError(f"Cannot read users file {path}; check its YAML and permissions.") from error
    if not isinstance(data, dict) or set(data) != {"users"} or not isinstance(data["users"], dict):
        raise ConfigurationError("The users file requires a 'users' mapping of usernames to password hashes.")
    for username, encoded in data["users"].items():
        if not username.strip() or len(username) > 150 or any(ord(char) < 32 for char in username):
            raise ConfigurationError("Usernames must contain 1 to 150 characters without control characters.")
        if not isinstance(encoded, str):
            raise ConfigurationError("Each user must have an encoded password string.")
        try:
            password_parts(encoded)
        except ValueError as error:
            raise ConfigurationError(f"Invalid password hash for user {username!r}: {error}") from error
    return MappingProxyType(data["users"])


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class LoginSession:
    username: str | None
    csrf_token: str
    expires: float


@dataclass(frozen=True, slots=True)
class AuthStore:
    path: Path
    users_path: Path
    dummy_password: str

    @property
    def users(self) -> Mapping[str, str]:
        try:
            return load_users(self.users_path)
        except ConfigurationError as error:
            raise AuthenticationError("The users file is unavailable or invalid.") from error

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        try:
            with closing(sqlite3.connect(self.path, timeout=10)) as connection, connection:
                yield connection
        except sqlite3.Error as error:
            raise AuthenticationError("Authentication storage is unavailable.") from error

    def initialize(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            raise AuthenticationError("Cannot create authentication storage.") from error
        with self.connection() as connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS auth_sessions (
                    token_hash TEXT PRIMARY KEY, username TEXT, credential_hash TEXT,
                    csrf_token TEXT NOT NULL, expires REAL NOT NULL
                )
            """)
            connection.execute("""
                CREATE TABLE IF NOT EXISTS login_attempts (
                    address_hash TEXT PRIMARY KEY, attempts INTEGER NOT NULL, expires REAL NOT NULL
                )
            """)

    def get(self, token: str | None) -> LoginSession | None:
        if not token or len(token) > 128:
            return None
        with self.connection() as connection:
            row = connection.execute(
                "SELECT username, credential_hash, csrf_token, expires FROM auth_sessions WHERE token_hash = ?",
                (_digest(token),),
            ).fetchone()
        if row is None or row[3] <= time.time():
            return None
        username, credential_hash, csrf_token, expires = row
        if username is not None:
            encoded = self.users.get(username)
            if encoded is None or not credential_hash or not secrets.compare_digest(credential_hash, _digest(encoded)):
                self.revoke(token)
                return None
        return LoginSession(username, csrf_token, expires)

    def create(
        self, username: str | None, previous: str | None = None, *, encoded: str | None = None,
    ) -> tuple[str, LoginSession]:
        token = secrets.token_urlsafe(32)
        login = LoginSession(username, secrets.token_urlsafe(32), time.time() + (
            SESSION_SECONDS if username is not None else 10 * 60
        ))
        with self.connection() as connection:
            connection.execute("DELETE FROM auth_sessions WHERE expires <= ?", (time.time(),))
            if previous:
                connection.execute("DELETE FROM auth_sessions WHERE token_hash = ?", (_digest(previous),))
            connection.execute("INSERT INTO auth_sessions VALUES (?, ?, ?, ?, ?)", (
                _digest(token), username, _digest(encoded) if encoded is not None else None,
                login.csrf_token, login.expires,
            ))
        return token, login

    def revoke(self, token: str | None) -> None:
        if token:
            with self.connection() as connection:
                connection.execute("DELETE FROM auth_sessions WHERE token_hash = ?", (_digest(token),))

    def allow_login(self, address: str) -> bool:
        # Count attempts before hashing, across workers, to bound expensive password checks.
        with self.connection() as connection:
            connection.execute("DELETE FROM login_attempts WHERE expires <= ?", (time.time(),))
            connection.execute("""
                INSERT INTO login_attempts VALUES (?, 1, ?)
                ON CONFLICT(address_hash) DO UPDATE SET attempts = attempts + 1
            """, (_digest(address), time.time() + 60))
            row = connection.execute(
                "SELECT attempts FROM login_attempts WHERE address_hash = ?", (_digest(address),),
            ).fetchone()
        return row[0] <= 10

    def clear_attempts(self, address: str) -> None:
        with self.connection() as connection:
            connection.execute("DELETE FROM login_attempts WHERE address_hash = ?", (_digest(address),))


def init_auth(app: Flask, settings_path: Path, users_path: str | Path | None = None) -> None:
    path = Path(
        users_path if users_path is not None else os.environ.get("LOG_VIEW_WEB_USERS", "users.yaml")
    ).resolve()
    load_users(path)
    secure = os.environ.get("LOG_VIEW_WEB_COOKIE_SECURE", "false").lower()
    if secure not in {"true", "false"}:
        raise ConfigurationError("LOG_VIEW_WEB_COOKIE_SECURE must be true or false.")
    app.config["AUTH_COOKIE_SECURE"] = secure == "true"
    store = AuthStore(
        Path(os.environ.get("LOG_VIEW_WEB_AUTH_DATABASE", str(settings_path.with_name("auth.sqlite3")))).resolve(),
        path, hash_password(secrets.token_urlsafe(32)),
    )
    store.initialize()
    app.extensions["auth_store"] = store
