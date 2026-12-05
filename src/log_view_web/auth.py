from abc import ABC, abstractmethod
from contextlib import closing, contextmanager
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import secrets
import sqlite3
import time
from types import MappingProxyType
from typing import Any, Iterator, Mapping
import urllib.error
import urllib.parse
import urllib.request

from flask import Flask
import yaml

from .config import (
    AuthSettings,
    ConfigurationError,
    LdapAuthConfig,
    LocalAuthConfig,
    OidcAuthConfig,
    _ConfigLoader,
)
from .passwords import hash_password, password_parts, verify_password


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
class UserIdentity:
    username: str
    provider: str
    display_name: str | None = None
    email: str | None = None
    encoded_credential: str | None = None


class BaseAuthProvider(ABC):
    @property
    @abstractmethod
    def provider_id(self) -> str:
        pass

    @property
    @abstractmethod
    def provider_type(self) -> str:
        pass

    @property
    @abstractmethod
    def display_name(self) -> str:
        pass

    @property
    def is_direct_password(self) -> bool:
        return False

    @property
    def is_sso(self) -> bool:
        return False

    def is_available(self) -> bool:
        return True

    def authenticate_credentials(self, username: str, password: str) -> UserIdentity | None:
        return None


class LocalYamlAuthProvider(BaseAuthProvider):
    def __init__(
        self,
        users_path: Path,
        provider_id: str = "local",
        display_name: str = "Local",
        dummy_password: str | None = None,
    ) -> None:
        self._users_path = users_path
        self._provider_id = provider_id
        self._display_name = display_name
        self._dummy_password = dummy_password or hash_password(secrets.token_urlsafe(32))

    @property
    def provider_id(self) -> str:
        return self._provider_id

    @property
    def provider_type(self) -> str:
        return "local"

    @property
    def display_name(self) -> str:
        return self._display_name

    @property
    def is_direct_password(self) -> bool:
        return True

    @property
    def users_path(self) -> Path:
        return self._users_path

    @property
    def dummy_password(self) -> str:
        return self._dummy_password

    @property
    def users(self) -> Mapping[str, str]:
        try:
            return load_users(self._users_path)
        except ConfigurationError as error:
            raise AuthenticationError("The users file is unavailable or invalid.") from error

    def get_user_hash(self, username: str) -> str | None:
        return self.users.get(username)

    def authenticate_credentials(self, username: str, password: str) -> UserIdentity | None:
        users = self.users
        encoded = users.get(username)
        matches = verify_password(password, encoded or self._dummy_password)
        if matches and encoded is not None:
            return UserIdentity(username=username, provider=self._provider_id, encoded_credential=encoded)
        return None


class LdapAuthProvider(BaseAuthProvider):
    def __init__(
        self,
        server_url: str,
        provider_id: str = "ldap",
        display_name: str = "LDAP",
        bind_dn_template: str | None = None,
        search_base: str | None = None,
        search_filter: str = "(uid={username})",
        bind_user_dn: str | None = None,
        bind_password: str | None = None,
        use_tls: bool = False,
        start_tls: bool = False,
        timeout: float = 5.0,
    ) -> None:
        self._server_url = server_url
        self._provider_id = provider_id
        self._display_name = display_name
        self._bind_dn_template = bind_dn_template
        self._search_base = search_base
        self._search_filter = search_filter
        self._bind_user_dn = bind_user_dn
        self._bind_password = bind_password
        self._use_tls = use_tls
        self._start_tls = start_tls
        self._timeout = timeout

    @property
    def provider_id(self) -> str:
        return self._provider_id

    @property
    def provider_type(self) -> str:
        return "ldap"

    @property
    def display_name(self) -> str:
        return self._display_name

    @property
    def is_direct_password(self) -> bool:
        return True

    def is_available(self) -> bool:
        try:
            import ldap3  # noqa: F401
            return True
        except ImportError:
            return False

    def authenticate_credentials(self, username: str, password: str) -> UserIdentity | None:
        if not username.strip() or len(username) > 150 or not password:
            return None
        try:
            import ldap3
            from ldap3.core.exceptions import LDAPCommunicationError, LDAPException, LDAPSocketOpenError
            from ldap3.utils.conv import escape_filter_chars
        except ImportError as error:
            raise AuthenticationError("LDAP provider requires 'ldap3'. Install with extra [ldap].") from error

        try:
            server = ldap3.Server(
                self._server_url,
                connect_timeout=max(1, int(self._timeout)),
                use_ssl=self._use_tls,
            )
            if self._bind_dn_template:
                user_dn = self._bind_dn_template.format(username=username)
                conn = ldap3.Connection(
                    server,
                    user=user_dn,
                    password=password,
                    auto_bind=False,
                    receive_timeout=max(1, int(self._timeout)),
                )
                if self._start_tls and not self._use_tls:
                    conn.open()
                    conn.start_tls()
                bound = conn.bind()
                if bound:
                    conn.unbind()
                    return UserIdentity(username=username, provider=self._provider_id)
                conn.unbind()
                return None
            elif self._search_base:
                conn = ldap3.Connection(
                    server,
                    user=self._bind_user_dn,
                    password=self._bind_password,
                    auto_bind=False,
                    receive_timeout=max(1, int(self._timeout)),
                )
                if self._start_tls and not self._use_tls:
                    conn.open()
                    conn.start_tls()
                if not conn.bind():
                    conn.unbind()
                    raise AuthenticationError("Failed to bind service account to LDAP server.")

                escaped_user = escape_filter_chars(username)
                search_filter = self._search_filter.format(username=escaped_user)
                conn.search(
                    search_base=self._search_base,
                    search_filter=search_filter,
                    attributes=["dn", "mail", "displayName", "cn", "sAMAccountName", "uid"],
                )
                if len(conn.entries) != 1:
                    conn.unbind()
                    return None
                user_entry = conn.entries[0]
                user_dn = user_entry.entry_dn
                conn.unbind()

                user_conn = ldap3.Connection(
                    server,
                    user=user_dn,
                    password=password,
                    auto_bind=False,
                    receive_timeout=max(1, int(self._timeout)),
                )
                if self._start_tls and not self._use_tls:
                    user_conn.open()
                    user_conn.start_tls()
                user_bound = user_conn.bind()
                if user_bound:
                    user_conn.unbind()
                    return UserIdentity(username=username, provider=self._provider_id)
                user_conn.unbind()
                return None
        except (LDAPSocketOpenError, LDAPCommunicationError) as error:
            raise AuthenticationError(f"LDAP server communication failed: {error}") from error
        except LDAPException as error:
            raise AuthenticationError(f"LDAP error: {error}") from error


class OidcAuthProvider(BaseAuthProvider):
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        provider_id: str = "entraid",
        display_name: str = "Entra ID",
        tenant_id: str | None = None,
        discovery_url: str | None = None,
        redirect_uri: str | None = None,
        scope: str = "openid profile email",
    ) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._provider_id = provider_id
        self._display_name = display_name
        self._tenant_id = tenant_id
        self._discovery_url = discovery_url
        self._redirect_uri = redirect_uri
        self._scope = scope

    @property
    def provider_id(self) -> str:
        return self._provider_id

    @property
    def provider_type(self) -> str:
        return "oidc"

    @property
    def display_name(self) -> str:
        return self._display_name

    @property
    def is_direct_password(self) -> bool:
        return False

    @property
    def is_sso(self) -> bool:
        return True

    @property
    def client_id(self) -> str:
        return self._client_id

    @property
    def client_secret(self) -> str:
        return self._client_secret

    @property
    def tenant_id(self) -> str | None:
        return self._tenant_id

    @property
    def discovery_url(self) -> str:
        if self._discovery_url:
            return self._discovery_url
        tenant = self._tenant_id or "common"
        return f"https://login.microsoftonline.com/{tenant}/v2.0/.well-known/openid-configuration"

    @property
    def scope(self) -> str:
        return self._scope

    def get_endpoints(self) -> dict[str, str]:
        if self._tenant_id and not self._discovery_url:
            tenant = self._tenant_id
            return {
                "authorization_endpoint": f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/authorize",
                "token_endpoint": f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token",
                "jwks_uri": f"https://login.microsoftonline.com/{tenant}/discovery/v2.0/keys",
            }
        try:
            req = urllib.request.Request(self.discovery_url, headers={"User-Agent": "log-view-web"})
            with urllib.request.urlopen(req, timeout=5) as response:
                return json.loads(response.read().decode("utf-8"))
        except Exception as error:
            raise AuthenticationError(f"Failed to fetch OIDC discovery configuration: {error}") from error

    def get_authorization_url(self, redirect_uri: str, state: str, nonce: str) -> str:
        endpoints = self.get_endpoints()
        auth_endpoint = endpoints.get("authorization_endpoint")
        if not auth_endpoint:
            raise AuthenticationError("Authorization endpoint missing from OIDC configuration.")
        effective_redirect = self._redirect_uri or redirect_uri
        params = {
            "client_id": self._client_id,
            "response_type": "code",
            "redirect_uri": effective_redirect,
            "response_mode": "query",
            "scope": self._scope,
            "state": state,
            "nonce": nonce,
        }
        return f"{auth_endpoint}?{urllib.parse.urlencode(params)}"

    def validate_callback(self, code: str, redirect_uri: str, nonce: str | None = None) -> UserIdentity:
        effective_redirect = self._redirect_uri or redirect_uri
        endpoints = self.get_endpoints()
        token_endpoint = endpoints.get("token_endpoint")
        if not token_endpoint:
            raise AuthenticationError("Token endpoint missing from OIDC configuration.")
        data = urllib.parse.urlencode({
            "client_id": self._client_id,
            "client_secret": self._client_secret,
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": effective_redirect,
        }).encode("utf-8")
        req = urllib.request.Request(
            token_endpoint,
            data=data,
            headers={"Content-Type": "application/x-www-form-urlencoded", "User-Agent": "log-view-web"},
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                token_data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            error_body = error.read().decode("utf-8", errors="replace")
            raise AuthenticationError(f"OIDC token exchange failed: {error.code} {error_body}") from error
        except Exception as error:
            raise AuthenticationError(f"OIDC token exchange failed: {error}") from error

        id_token = token_data.get("id_token")
        claims: dict[str, Any] = {}
        if id_token:
            try:
                import base64
                parts = id_token.split(".")
                if len(parts) >= 2:
                    padded = parts[1] + "=" * (-len(parts[1]) % 4)
                    claims = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
            except Exception as error:
                raise AuthenticationError(f"Invalid ID token payload: {error}") from error

        username = (
            claims.get("preferred_username")
            or claims.get("upn")
            or claims.get("email")
            or claims.get("unique_name")
            or claims.get("sub")
            or claims.get("name")
        )
        if not username or not isinstance(username, str):
            raise AuthenticationError("Could not extract a valid username from OIDC token.")
        username = username.strip()
        if len(username) > 150 or any(ord(char) < 32 for char in username):
            username = "".join(c for c in username if ord(c) >= 32)[:150].strip()
            if not username:
                raise AuthenticationError("Extracted username contains only invalid characters.")
        return UserIdentity(
            username=username,
            provider=self._provider_id,
            display_name=claims.get("name"),
            email=claims.get("email"),
        )


class AuthProviderManager:
    def __init__(self, providers: tuple[BaseAuthProvider, ...], dummy_password: str | None = None) -> None:
        self._providers = providers
        self._dummy_password = dummy_password or hash_password(secrets.token_urlsafe(32))

    @property
    def providers(self) -> tuple[BaseAuthProvider, ...]:
        return self._providers

    @property
    def dummy_password(self) -> str:
        return self._dummy_password

    def get_provider(self, provider_id: str) -> BaseAuthProvider | None:
        for p in self._providers:
            if p.provider_id == provider_id:
                return p
        return None

    def get_local_provider(self) -> LocalYamlAuthProvider | None:
        for p in self._providers:
            if isinstance(p, LocalYamlAuthProvider):
                return p
        return None

    def has_password_auth(self) -> bool:
        return any(p.is_direct_password for p in self._providers)

    def get_sso_providers(self) -> list[dict[str, str]]:
        return [
            {
                "id": p.provider_id,
                "name": p.display_name,
                "auth_url": f"/api/auth/oauth/login?provider={p.provider_id}",
            }
            for p in self._providers if p.is_sso
        ]

    def authenticate_credentials(self, username: str, password: str) -> UserIdentity | None:
        for provider in self._providers:
            if provider.is_direct_password:
                identity = provider.authenticate_credentials(username, password)
                if identity is not None:
                    return identity
        verify_password(password, self._dummy_password)
        return None


@dataclass(frozen=True, slots=True)
class AuthStore:
    path: Path
    provider_manager: AuthProviderManager
    dummy_password: str
    anonymous: bool = False

    @property
    def is_anonymous(self) -> bool:
        return self.anonymous

    @property
    def local_provider(self) -> LocalYamlAuthProvider | None:
        return self.provider_manager.get_local_provider()

    @property
    def users_path(self) -> Path:
        local = self.local_provider
        if local is not None:
            return local.users_path
        return self.path.parent / "users.yaml"

    @property
    def users(self) -> Mapping[str, str]:
        local = self.local_provider
        if local is not None:
            return local.users
        return MappingProxyType({})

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
                    csrf_token TEXT NOT NULL, expires REAL NOT NULL, provider TEXT
                )
            """)
            columns = [row[1] for row in connection.execute("PRAGMA table_info(auth_sessions)").fetchall()]
            if "provider" not in columns:
                connection.execute("ALTER TABLE auth_sessions ADD COLUMN provider TEXT")
            connection.execute("""
                CREATE TABLE IF NOT EXISTS login_attempts (
                    address_hash TEXT PRIMARY KEY, attempts INTEGER NOT NULL, expires REAL NOT NULL
                )
            """)
            connection.execute("""
                CREATE TABLE IF NOT EXISTS oauth_states (
                    state_hash TEXT PRIMARY KEY, provider_id TEXT NOT NULL, nonce TEXT NOT NULL, expires REAL NOT NULL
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
        if username is not None and credential_hash is not None:
            local = self.local_provider
            if local is not None:
                encoded = local.get_user_hash(username)
                if encoded is None or not secrets.compare_digest(credential_hash, _digest(encoded)):
                    self.revoke(token)
                    return None
            else:
                self.revoke(token)
                return None
        return LoginSession(username, csrf_token, expires)

    def create(
        self,
        username: str | None,
        previous: str | None = None,
        *,
        encoded: str | None = None,
        provider: str | None = None,
    ) -> tuple[str, LoginSession]:
        token = secrets.token_urlsafe(32)
        login = LoginSession(username, secrets.token_urlsafe(32), time.time() + (
            SESSION_SECONDS if username is not None else 10 * 60
        ))
        with self.connection() as connection:
            connection.execute("DELETE FROM auth_sessions WHERE expires <= ?", (time.time(),))
            if previous:
                connection.execute("DELETE FROM auth_sessions WHERE token_hash = ?", (_digest(previous),))
            connection.execute("INSERT INTO auth_sessions VALUES (?, ?, ?, ?, ?, ?)", (
                _digest(token), username, _digest(encoded) if encoded is not None else None,
                login.csrf_token, login.expires, provider,
            ))
        return token, login

    def revoke(self, token: str | None) -> None:
        if token:
            with self.connection() as connection:
                connection.execute("DELETE FROM auth_sessions WHERE token_hash = ?", (_digest(token),))

    def allow_login(self, address: str) -> bool:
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

    def store_oauth_state(self, state: str, provider_id: str, nonce: str, ttl: float = 600.0) -> None:
        with self.connection() as connection:
            connection.execute("DELETE FROM oauth_states WHERE expires <= ?", (time.time(),))
            connection.execute("INSERT INTO oauth_states VALUES (?, ?, ?, ?)", (
                _digest(state), provider_id, nonce, time.time() + ttl,
            ))

    def pop_oauth_state(self, state: str) -> tuple[str, str] | None:
        if not state:
            return None
        with self.connection() as connection:
            connection.execute("DELETE FROM oauth_states WHERE expires <= ?", (time.time(),))
            row = connection.execute(
                "SELECT provider_id, nonce FROM oauth_states WHERE state_hash = ? AND expires > ?",
                (_digest(state), time.time()),
            ).fetchone()
            if row is not None:
                connection.execute("DELETE FROM oauth_states WHERE state_hash = ?", (_digest(state),))
                return row[0], row[1]
        return None


def init_auth(
    app: Flask,
    settings_path: Path,
    users_path: str | Path | None = None,
    auth_settings: AuthSettings | None = None,
) -> None:
    secure_env = os.environ.get("LOG_VIEW_WEB_COOKIE_SECURE")
    if secure_env is not None:
        if secure_env.lower() not in {"true", "false"}:
            raise ConfigurationError("LOG_VIEW_WEB_COOKIE_SECURE must be true or false.")
        cookie_secure = secure_env.lower() == "true"
    elif auth_settings is not None and auth_settings.cookie_secure is not None:
        cookie_secure = auth_settings.cookie_secure
    else:
        cookie_secure = False
    app.config["AUTH_COOKIE_SECURE"] = cookie_secure

    is_anonymous = auth_settings.anonymous if auth_settings is not None else False
    app.config["AUTH_ANONYMOUS"] = is_anonymous

    dummy_password = hash_password(secrets.token_urlsafe(32))
    providers: list[BaseAuthProvider] = []

    if auth_settings is not None and auth_settings.providers:
        for provider_cfg in auth_settings.providers:
            if isinstance(provider_cfg, LocalAuthConfig):
                p_path = Path(
                    provider_cfg.users_file
                    if provider_cfg.users_file is not None
                    else (users_path if users_path is not None else os.environ.get("LOG_VIEW_WEB_USERS", "users.yaml"))
                ).resolve()
                if is_anonymous:
                    if p_path.exists():
                        try:
                            load_users(p_path)
                            providers.append(LocalYamlAuthProvider(p_path, provider_cfg.id, provider_cfg.name, dummy_password))
                        except ConfigurationError:
                            pass
                else:
                    load_users(p_path)
                    providers.append(LocalYamlAuthProvider(p_path, provider_cfg.id, provider_cfg.name, dummy_password))
            elif isinstance(provider_cfg, LdapAuthConfig):
                providers.append(LdapAuthProvider(
                    server_url=provider_cfg.server_url,
                    provider_id=provider_cfg.id,
                    display_name=provider_cfg.name,
                    bind_dn_template=provider_cfg.bind_dn_template,
                    search_base=provider_cfg.search_base,
                    search_filter=provider_cfg.search_filter,
                    bind_user_dn=provider_cfg.bind_user_dn,
                    bind_password=provider_cfg.bind_password,
                    use_tls=provider_cfg.use_tls,
                    start_tls=provider_cfg.start_tls,
                    timeout=provider_cfg.timeout,
                ))
            elif isinstance(provider_cfg, OidcAuthConfig):
                providers.append(OidcAuthProvider(
                    client_id=provider_cfg.client_id,
                    client_secret=provider_cfg.client_secret,
                    provider_id=provider_cfg.id,
                    display_name=provider_cfg.name,
                    tenant_id=provider_cfg.tenant_id,
                    discovery_url=provider_cfg.discovery_url,
                    redirect_uri=provider_cfg.redirect_uri,
                    scope=provider_cfg.scope,
                ))
    else:
        p_path = Path(
            users_path if users_path is not None else os.environ.get("LOG_VIEW_WEB_USERS", "users.yaml")
        ).resolve()
        if is_anonymous:
            if p_path.exists():
                try:
                    load_users(p_path)
                    providers.append(LocalYamlAuthProvider(p_path, "local", "Local", dummy_password))
                except ConfigurationError:
                    pass
        else:
            load_users(p_path)
            providers.append(LocalYamlAuthProvider(p_path, "local", "Local", dummy_password))

    manager = AuthProviderManager(tuple(providers), dummy_password)
    store = AuthStore(
        Path(os.environ.get("LOG_VIEW_WEB_AUTH_DATABASE", str(settings_path.with_name("auth.sqlite3")))).resolve(),
        manager, dummy_password, anonymous=is_anonymous,
    )
    store.initialize()
    app.extensions["auth_store"] = store
    app.extensions["auth_manager"] = manager
