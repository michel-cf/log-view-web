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
class AppConfiguration:
    locations: tuple[LogLocation, ...] = ()
    socketio: SocketIOSettings = SocketIOSettings()
    line_buffer_size: int = LINE_BUFFER_SIZE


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
        or data.keys() - {"locations", "socketio", "line_buffer_size"}
    ):
        raise ConfigurationError(
            "Configuration requires a 'locations' list and optional 'socketio' and "
            "'line_buffer_size' settings."
        )
    if not isinstance(data["locations"], list):
        raise ConfigurationError("'locations' must be a list.")
    socketio = _socketio_settings(data.get("socketio", {}))
    try:
        line_buffer_size = validate_line_buffer_size(data.get("line_buffer_size", LINE_BUFFER_SIZE))
    except ValueError as error:
        raise ConfigurationError(str(error)) from error

    locations: list[LogLocation] = []
    seen: set[str] = set()
    for index, item in enumerate(data["locations"], start=1):
        context = f"Location {index}"
        if not isinstance(item, dict) or not {"id", "base_path", "selectors"} <= item.keys():
            raise ConfigurationError(f"{context} requires id, base_path, and selectors.")
        if item.keys() - {"id", "name", "base_path", "selectors", "rolled_files"}:
            raise ConfigurationError(f"{context} contains unknown settings.")
        location_id = _text(item["id"], f"{context} id")
        if re.fullmatch(r"[A-Za-z0-9_-]+", location_id) is None or location_id in seen:
            raise ConfigurationError(f"{context} id must be unique and use letters, digits, '_' or '-'.")
        name = _text(item.get("name", location_id), f"{context} name")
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
        locations.append(LogLocation(location_id, name, base_path, tuple(selectors), tuple(rolled_files)))
        seen.add(location_id)
    return AppConfiguration(tuple(locations), socketio, line_buffer_size)


def load_locations(config_path: str | Path | None = None) -> tuple[LogLocation, ...]:
    return load_configuration(config_path).locations
