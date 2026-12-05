from dataclasses import dataclass, field
import os
from pathlib import Path
import re

import yaml

from .log_reader import LINE_BUFFER_SIZE, validate_line_buffer_size


class ConfigurationError(ValueError):
    pass


class _ConfigLoader(yaml.SafeLoader):
    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[str, object]:
        mapping: dict[str, object] = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if not isinstance(key, str):
                raise ConfigurationError("YAML mapping keys must be strings.")
            if key in mapping:
                raise ConfigurationError(f"Duplicate YAML key: {key}.")
            mapping[key] = self.construct_object(value_node, deep=deep)
        return mapping


@dataclass(frozen=True, slots=True)
class RolledFileRule:
    pattern: re.Pattern[str]
    log_file: str


@dataclass(frozen=True, slots=True)
class LogLocation:
    id: str
    name: str
    base_path: Path
    selectors: tuple[re.Pattern[str], ...]
    rolled_files: tuple[RolledFileRule, ...] = ()
    type: str = "local"
    host: str | None = None
    auth_key: str | None = None
    tls_ca_cert: Path | None = None
    insecure_skip_verify: bool = False
    timeout: float = 10.0

    @property
    def is_remote(self) -> bool:
        return self.type == "remote"

    def matches(self, filename: str) -> bool:
        return any(selector.fullmatch(filename) for selector in self.selectors)

    def rolled_parent(self, filename: str) -> str | None:
        for rule in self.rolled_files:
            match = rule.pattern.fullmatch(filename)
            if match is not None:
                return match.expand(rule.log_file)
        return None


def _text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigurationError(f"{field} must be a nonempty string.")
    return value


@dataclass(frozen=True, slots=True)
class SocketIOSettings:
    message_queue: str | None = field(default=None, repr=False)
    channel: str = "flask-socketio"


@dataclass(frozen=True, slots=True)
class LocalAuthConfig:
    id: str = "local"
    name: str = "Local"
    type: str = "local"
    users_file: str | None = None


@dataclass(frozen=True, slots=True)
class LdapAuthConfig:
    server_url: str
    id: str = "ldap"
    name: str = "LDAP"
    type: str = "ldap"
    bind_dn_template: str | None = None
    search_base: str | None = None
    search_filter: str = "(uid={username})"
    bind_user_dn: str | None = None
    bind_password: str | None = None
    use_tls: bool = False
    start_tls: bool = False
    timeout: float = 5.0


@dataclass(frozen=True, slots=True)
class OidcAuthConfig:
    client_id: str
    client_secret: str
    id: str = "entraid"
    name: str = "Entra ID"
    type: str = "oidc"
    tenant_id: str | None = None
    discovery_url: str | None = None
    redirect_uri: str | None = None
    scope: str = "openid profile email"


AuthProviderConfig = LocalAuthConfig | LdapAuthConfig | OidcAuthConfig


@dataclass(frozen=True, slots=True)
class AuthSettings:
    providers: tuple[AuthProviderConfig, ...] = ()
    cookie_secure: bool | None = None
    anonymous: bool = False


@dataclass(frozen=True, slots=True)
class AppConfiguration:
    locations: tuple[LogLocation, ...] = ()
    socketio: SocketIOSettings = SocketIOSettings()
    line_buffer_size: int = LINE_BUFFER_SIZE
    auth: AuthSettings = AuthSettings()


def _socketio_settings(value: object) -> SocketIOSettings:
    if not isinstance(value, dict) or value.keys() - {"message_queue", "channel"}:
        raise ConfigurationError("'socketio' must be a mapping containing only message_queue and channel.")
    queue = value.get("message_queue")
    if queue is not None:
        queue = _text(queue, "socketio.message_queue")
        if (
            re.match(r"^[a-z][a-z0-9+.-]*://", queue) is None
            or any(character.isspace() or ord(character) < 32 or ord(character) == 127 for character in queue)
        ):
            raise ConfigurationError("socketio.message_queue must be a queue URL with a scheme and no whitespace.")
    channel = _text(value.get("channel", "flask-socketio"), "socketio.channel")
    if any(ord(character) < 32 or ord(character) == 127 for character in channel):
        raise ConfigurationError("socketio.channel must not contain control characters.")
    if "channel" in value and queue is None:
        raise ConfigurationError("socketio.channel requires socketio.message_queue.")
    return SocketIOSettings(queue, channel)


def _auth_settings(value: object) -> AuthSettings:
    if value is None:
        return AuthSettings()
    if not isinstance(value, dict) or value.keys() - {"providers", "cookie_secure", "anonymous", "disabled"}:
        raise ConfigurationError(
            "'auth' must be a mapping containing only 'providers', 'cookie_secure', 'anonymous', and 'disabled'."
        )
    cookie_secure = value.get("cookie_secure")
    if cookie_secure is not None and not isinstance(cookie_secure, bool):
        raise ConfigurationError("auth.cookie_secure must be a boolean.")
    raw_anonymous = value.get("anonymous")
    if raw_anonymous is not None and not isinstance(raw_anonymous, bool):
        raise ConfigurationError("auth.anonymous must be a boolean.")
    raw_disabled = value.get("disabled")
    if raw_disabled is not None and not isinstance(raw_disabled, bool):
        raise ConfigurationError("auth.disabled must be a boolean.")
    is_anonymous = bool(raw_anonymous or raw_disabled)
    raw_providers = value.get("providers")
    if raw_providers is None:
        return AuthSettings(providers=(), cookie_secure=cookie_secure, anonymous=is_anonymous)
    if not isinstance(raw_providers, list):
        raise ConfigurationError("auth.providers must be a list.")
    providers: list[AuthProviderConfig] = []
    seen: set[str] = set()
    for index, item in enumerate(raw_providers, start=1):
        context = f"Auth provider {index}"
        if not isinstance(item, dict) or "type" not in item:
            raise ConfigurationError(f"{context} requires a 'type'.")
        provider_type = _text(item["type"], f"{context} type").lower()
        if provider_type in {"local", "local_yaml", "yaml"}:
            if item.keys() - {"type", "id", "name", "users_file"}:
                raise ConfigurationError(f"{context} contains unknown settings.")
            provider_id = _text(item.get("id", "local"), f"{context} id")
            if re.fullmatch(r"[A-Za-z0-9_-]+", provider_id) is None or provider_id in seen:
                raise ConfigurationError(f"{context} id must be unique and use letters, digits, '_' or '-'.")
            name = _text(item.get("name", "Local"), f"{context} name")
            users_file = _text(item["users_file"], f"{context} users_file") if "users_file" in item else None
            providers.append(LocalAuthConfig(id=provider_id, name=name, type="local", users_file=users_file))
            seen.add(provider_id)
        elif provider_type in {"ldap", "active_directory"}:
            if item.keys() - {
                "type", "id", "name", "server_url", "bind_dn_template",
                "search_base", "search_filter", "bind_user_dn", "bind_password",
                "use_tls", "start_tls", "timeout",
            }:
                raise ConfigurationError(f"{context} contains unknown settings.")
            if "server_url" not in item:
                raise ConfigurationError(f"{context} requires server_url.")
            server_url = _text(item["server_url"], f"{context} server_url")
            bind_dn_template = _text(item["bind_dn_template"], f"{context} bind_dn_template") if "bind_dn_template" in item else None
            search_base = _text(item["search_base"], f"{context} search_base") if "search_base" in item else None
            if bind_dn_template is None and search_base is None:
                raise ConfigurationError(f"{context} requires either bind_dn_template or search_base.")
            search_filter = _text(item.get("search_filter", "(uid={username})"), f"{context} search_filter")
            bind_user_dn = _text(item["bind_user_dn"], f"{context} bind_user_dn") if "bind_user_dn" in item else None
            bind_password = _text(item["bind_password"], f"{context} bind_password") if "bind_password" in item else None
            use_tls = item.get("use_tls", False)
            if not isinstance(use_tls, bool):
                raise ConfigurationError(f"{context} use_tls must be a boolean.")
            start_tls = item.get("start_tls", False)
            if not isinstance(start_tls, bool):
                raise ConfigurationError(f"{context} start_tls must be a boolean.")
            timeout = item.get("timeout", 5.0)
            if not isinstance(timeout, (int, float)) or timeout <= 0:
                raise ConfigurationError(f"{context} timeout must be a positive number.")
            provider_id = _text(item.get("id", "ldap"), f"{context} id")
            if re.fullmatch(r"[A-Za-z0-9_-]+", provider_id) is None or provider_id in seen:
                raise ConfigurationError(f"{context} id must be unique and use letters, digits, '_' or '-'.")
            name = _text(item.get("name", "LDAP"), f"{context} name")
            providers.append(LdapAuthConfig(
                id=provider_id, name=name, type="ldap", server_url=server_url,
                bind_dn_template=bind_dn_template, search_base=search_base,
                search_filter=search_filter, bind_user_dn=bind_user_dn,
                bind_password=bind_password, use_tls=use_tls, start_tls=start_tls,
                timeout=float(timeout),
            ))
            seen.add(provider_id)
        elif provider_type in {"oidc", "entraid", "entra_id", "oauth2"}:
            if item.keys() - {
                "type", "id", "name", "client_id", "client_secret",
                "tenant_id", "discovery_url", "redirect_uri", "scope",
            }:
                raise ConfigurationError(f"{context} contains unknown settings.")
            if "client_id" not in item or "client_secret" not in item:
                raise ConfigurationError(f"{context} requires client_id and client_secret.")
            client_id = _text(item["client_id"], f"{context} client_id")
            client_secret = _text(item["client_secret"], f"{context} client_secret")
            tenant_id = _text(item["tenant_id"], f"{context} tenant_id") if "tenant_id" in item else None
            discovery_url = _text(item["discovery_url"], f"{context} discovery_url") if "discovery_url" in item else None
            if tenant_id is None and discovery_url is None:
                raise ConfigurationError(f"{context} requires tenant_id or discovery_url.")
            redirect_uri = _text(item["redirect_uri"], f"{context} redirect_uri") if "redirect_uri" in item else None
            scope = _text(item.get("scope", "openid profile email"), f"{context} scope")
            default_id = "entraid" if "entra" in provider_type else "oidc"
            default_name = "Entra ID" if "entra" in provider_type else "OIDC"
            provider_id = _text(item.get("id", default_id), f"{context} id")
            if re.fullmatch(r"[A-Za-z0-9_-]+", provider_id) is None or provider_id in seen:
                raise ConfigurationError(f"{context} id must be unique and use letters, digits, '_' or '-'.")
            name = _text(item.get("name", default_name), f"{context} name")
            providers.append(OidcAuthConfig(
                id=provider_id, name=name, type="oidc", client_id=client_id,
                client_secret=client_secret, tenant_id=tenant_id,
                discovery_url=discovery_url, redirect_uri=redirect_uri, scope=scope,
            ))
            seen.add(provider_id)
        else:
            raise ConfigurationError(f"{context} has unsupported type {provider_type!r}.")
    return AuthSettings(tuple(providers), cookie_secure=cookie_secure, anonymous=is_anonymous)


def load_configuration(config_path: str | Path | None = None) -> AppConfiguration:
    selected = (
        config_path if config_path is not None
        else os.environ.get("LOG_VIEW_WEB_CONFIG")
    )
    path = Path(selected) if selected is not None else Path("log-view-web.yaml")
    try:
        content = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError as error:
        if selected is None:
            return AppConfiguration()
        raise ConfigurationError(f"Configuration file not found: {path}") from error
    except (OSError, UnicodeError) as error:
        raise ConfigurationError(f"Cannot read configuration {path}: {error}") from error

    try:
        data = yaml.load(content, Loader=_ConfigLoader)
    except yaml.YAMLError as error:
        raise ConfigurationError(f"Invalid YAML in {path}: {error}") from error
    if (
        not isinstance(data, dict)
        or "locations" not in data
        or data.keys() - {"locations", "socketio", "line_buffer_size", "auth"}
    ):
        raise ConfigurationError(
            "Configuration requires a 'locations' list and optional 'socketio', 'auth', and "
            "'line_buffer_size' settings."
        )
    if not isinstance(data["locations"], list):
        raise ConfigurationError("'locations' must be a list.")
    socketio = _socketio_settings(data.get("socketio", {}))
    auth = _auth_settings(data.get("auth"))
    try:
        line_buffer_size = validate_line_buffer_size(data.get("line_buffer_size", LINE_BUFFER_SIZE))
    except ValueError as error:
        raise ConfigurationError(str(error)) from error

    locations: list[LogLocation] = []
    seen: set[str] = set()
    for index, item in enumerate(data["locations"], start=1):
        context = f"Location {index}"
        if not isinstance(item, dict) or "id" not in item:
            raise ConfigurationError(f"{context} requires id.")
        if item.keys() - {
            "id", "name", "type", "base_path", "selectors", "rolled_files",
            "host", "auth_key", "tls_ca_cert", "insecure_skip_verify", "timeout",
        }:
            raise ConfigurationError(f"{context} contains unknown settings.")
        location_id = _text(item["id"], f"{context} id")
        if re.fullmatch(r"[A-Za-z0-9_-]+", location_id) is None or location_id in seen:
            raise ConfigurationError(f"{context} id must be unique and use letters, digits, '_' or '-'.")
        name = _text(item.get("name", location_id), f"{context} name")
        location_type = _text(item.get("type", "local"), f"{context} type").lower()

        if location_type == "remote":
            if not {"id", "host", "auth_key", "selectors"} <= item.keys():
                raise ConfigurationError(f"{context} requires id, host, auth_key, and selectors.")
            host = _text(item["host"], f"{context} host")
            auth_key = _text(item["auth_key"], f"{context} auth_key")
            tls_ca_cert: Path | None = None
            if "tls_ca_cert" in item and item["tls_ca_cert"] is not None:
                ca_text = _text(item["tls_ca_cert"], f"{context} tls_ca_cert")
                tls_ca_cert = Path(ca_text)
                if not tls_ca_cert.is_absolute():
                    tls_ca_cert = path.resolve().parent / tls_ca_cert
                if not tls_ca_cert.is_file():
                    raise ConfigurationError(f"{context} tls_ca_cert file not found: {tls_ca_cert}")
            insecure_skip_verify = item.get("insecure_skip_verify", False)
            if not isinstance(insecure_skip_verify, bool):
                raise ConfigurationError(f"{context} insecure_skip_verify must be a boolean.")
            raw_timeout = item.get("timeout", 10.0)
            if not isinstance(raw_timeout, (int, float)) or raw_timeout <= 0:
                raise ConfigurationError(f"{context} timeout must be a positive number.")
            timeout = float(raw_timeout)
            base_text = item.get("base_path", f"remote://{location_id}")
            base_path = Path(base_text) if isinstance(base_text, str) else Path(f"remote://{location_id}")
        elif location_type == "local":
            if not {"id", "base_path", "selectors"} <= item.keys():
                raise ConfigurationError(f"{context} requires id, base_path, and selectors.")
            base_text = _text(item["base_path"], f"{context} base_path")
            if "\0" in base_text:
                raise ConfigurationError(f"{context} base_path contains a null character.")
            base_path = Path(base_text)
            if not base_path.is_absolute():
                base_path = path.resolve().parent / base_path
            try:
                base_path = base_path.resolve()
            except (OSError, ValueError) as error:
                raise ConfigurationError(f"{context} base_path is invalid: {error}") from error
            host = None
            auth_key = None
            tls_ca_cert = None
            insecure_skip_verify = False
            timeout = 10.0
        else:
            raise ConfigurationError(f"{context} has unsupported type {location_type!r}.")

        patterns = item["selectors"]
        if not isinstance(patterns, list) or not patterns:
            raise ConfigurationError(f"{context} selectors must be a nonempty list.")
        selectors: list[re.Pattern[str]] = []
        for pattern in patterns:
            pattern = _text(pattern, f"{context} selector")
            try:
                selectors.append(re.compile(pattern))
            except re.error as error:
                raise ConfigurationError(f"{context} has an invalid selector {pattern!r}: {error}") from error
        rules = item.get("rolled_files", [])
        if not isinstance(rules, list):
            raise ConfigurationError(f"{context} rolled_files must be a list.")
        rolled_files: list[RolledFileRule] = []
        for rule in rules:
            if not isinstance(rule, dict) or set(rule) != {"pattern", "log_file"}:
                raise ConfigurationError(f"{context} rolled_files rules require pattern and log_file.")
            pattern_text = _text(rule["pattern"], f"{context} rolled_files pattern")
            log_file = _text(rule["log_file"], f"{context} rolled_files log_file")
            try:
                pattern = re.compile(pattern_text)
                # sub validates replacement references even when there is no match.
                pattern.sub(log_file, "", count=1)
            except (re.error, IndexError) as error:
                raise ConfigurationError(f"{context} has an invalid rolled_files rule: {error}") from error
            rolled_files.append(RolledFileRule(pattern, log_file))
        locations.append(LogLocation(
            id=location_id,
            name=name,
            base_path=base_path,
            selectors=tuple(selectors),
            rolled_files=tuple(rolled_files),
            type=location_type,
            host=host,
            auth_key=auth_key,
            tls_ca_cert=tls_ca_cert,
            insecure_skip_verify=insecure_skip_verify,
            timeout=timeout,
        ))
        seen.add(location_id)
    return AppConfiguration(tuple(locations), socketio, line_buffer_size, auth)


def load_locations(config_path: str | Path | None = None) -> tuple[LogLocation, ...]:
    return load_configuration(config_path).locations
