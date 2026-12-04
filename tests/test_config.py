from pathlib import Path

import pytest
import yaml

from log_view_web import create_app
from log_view_web.config import (
    AppConfiguration, ConfigurationError, SocketIOSettings, load_configuration, load_locations,
)


def write_config(tmp_path, data):
    path = tmp_path / "settings.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


def location(**overrides):
    return {"id": "app", "base_path": "logs", "selectors": [r".*\.log"], **overrides}


def test_locations_resolve_relative_to_config_and_match_full_names(tmp_path, monkeypatch):
    path = write_config(tmp_path, {"locations": [
        location(selectors=[r".*\.log", r"server\.log\.\d+"]),
        location(id="other", name="Other logs", base_path=str(tmp_path / "other")),
    ]})
    monkeypatch.chdir(tmp_path.parent)
    first, second = load_locations(path)
    assert first.id == first.name == "app"
    assert first.base_path == tmp_path / "logs"
    assert first.matches("app.log")
    assert first.matches("server.log.1")
    assert not first.matches("app.log.zip")
    assert not first.matches("app.LOG")
    assert second.name == "Other logs"


def test_default_and_environment_selection(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("LOG_VIEW_WEB_CONFIG", raising=False)
    assert load_locations() == ()
    default = tmp_path / "log-view-web.yaml"
    default.write_text("locations: []", encoding="utf-8")
    assert load_locations() == ()
    path = write_config(tmp_path, {"locations": [location()]})
    monkeypatch.setenv("LOG_VIEW_WEB_CONFIG", str(path))
    assert create_app().config["LOG_LOCATIONS"][0].id == "app"
    assert load_locations(default) == ()
    monkeypatch.setenv("LOG_VIEW_WEB_CONFIG", str(tmp_path / "missing.yaml"))
    with pytest.raises(ConfigurationError, match="not found"):
        create_app()


def test_line_buffer_size_default_and_override(tmp_path):
    legacy = load_configuration(write_config(tmp_path, {"locations": []}))
    assert legacy == AppConfiguration()
    configured = load_configuration(write_config(
        tmp_path, {"locations": [], "line_buffer_size": 2500},
    ))
    assert configured.line_buffer_size == 2500
    assert create_app(
        write_config(tmp_path, {"locations": [], "line_buffer_size": 321}),
    ).config["LINE_BUFFER_SIZE"] == 321


@pytest.mark.parametrize("value", [None, True, False, 0, -1, 1.5, "100", 1_000_001])
def test_invalid_line_buffer_size_is_rejected(tmp_path, value):
    with pytest.raises(ConfigurationError, match="Line buffer size"):
        load_configuration(write_config(
            tmp_path, {"locations": [], "line_buffer_size": value},
        ))


@pytest.mark.parametrize("data", [
    None, [], {}, {"locations": None}, {"locations": {}},
    {"locations": [], "extra": True}, {"locations": [None]},
    {"locations": [{}]}, {"locations": [location(extra=True)]},
    {"locations": [location(id="")]}, {"locations": [location(id=3)]},
    {"locations": [location(id="../app")]},
    {"locations": [location(), location()]},
    {"locations": [location(name=" ")]}, {"locations": [location(base_path=False)]},
    {"locations": [location(base_path="\0")]},
    {"locations": [location(selectors=[])]},
    {"locations": [location(selectors="*.log")]},
    {"locations": [location(selectors=[False])]},
    {"locations": [location(selectors=[""])]},
    {"locations": [location(selectors=["["])]},
])
def test_invalid_schema_is_rejected(tmp_path, data):
    with pytest.raises(ConfigurationError):
        create_app(write_config(tmp_path, data))


@pytest.mark.parametrize("content", [
    "locations: [",
    "locations: []\nlocations: []",
    "locations:\n  - id: app\n    id: duplicate",
    "1: []",
    "!!python/object/apply:os.system ['echo unsafe']",
])
def test_invalid_or_unsafe_yaml_is_rejected(tmp_path, content):
    path = tmp_path / "settings.yaml"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ConfigurationError):
        load_locations(path)


def test_bom_and_inline_regex_flags(tmp_path):
    path = tmp_path / "settings.yaml"
    path.write_text(yaml.safe_dump({"locations": [
        location(selectors=[r"(?i).*\.log"]),
    ]}), encoding="utf-8-sig")
    assert load_locations(path)[0].matches("APP.LOG")


def test_unreadable_configuration_reports_error(tmp_path, monkeypatch):
    def denied(*args, **kwargs):
        raise PermissionError("denied")
    monkeypatch.setattr(Path, "read_text", denied)
    with pytest.raises(ConfigurationError, match="Cannot read configuration"):
        load_locations(tmp_path / "settings.yaml")


@pytest.mark.parametrize("rules", [
    None, ".*", {}, [None], [{}],
    [{"pattern": ".*", "log_file": "app.log", "extra": True}],
    [{"pattern": "", "log_file": "app.log"}],
    [{"pattern": "[", "log_file": "app.log"}],
    [{"pattern": ".*", "log_file": ""}],
    [{"pattern": ".*", "log_file": r"\g<missing>"}],
    [{"pattern": ".*", "log_file": r"\2"}],
    [{"pattern": ".*", "log_file": r"\q"}],
])
def test_invalid_rolled_file_configuration(tmp_path, rules):
    with pytest.raises(ConfigurationError):
        load_locations(write_config(tmp_path, {"locations": [location(rolled_files=rules)]}))


def test_rolled_rules_and_legacy_default(tmp_path):
    rules = [{"pattern": r"(?P<base>.+\.log)\.\d+(?:\.gz)?", "log_file": r"\g<base>"}]
    parsed = load_locations(write_config(tmp_path, {"locations": [location(rolled_files=rules)]}))[0]
    assert parsed.rolled_parent("app.log.1.gz") == "app.log"
    assert parsed.rolled_parent("app.log") is None
    legacy = load_locations(write_config(tmp_path, {"locations": [location()]}))[0]
    assert legacy.rolled_files == ()


@pytest.mark.parametrize("section", [{}, {"message_queue": None}])
def test_queue_settings_are_optional(tmp_path, monkeypatch, section):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("LOG_VIEW_WEB_CONFIG", raising=False)
    assert load_configuration().socketio == SocketIOSettings()
    legacy = write_config(tmp_path, {"locations": []})
    assert load_configuration(legacy).socketio == SocketIOSettings()
    path = write_config(tmp_path, {"locations": [], "socketio": section})
    app = create_app(path)
    assert app.extensions["socketio"].server.manager.__class__.__name__ == "Manager"
    assert load_configuration(path).socketio == SocketIOSettings()


@pytest.mark.parametrize("url", [
    "redis://", "rediss://localhost:6379/0", "amqp://", "amqps://localhost:5671//",
    "kafka://localhost:9092", "sqs://", "memory://", "sqla+sqlite:///queue.sqlite3",
])
def test_queue_urls_and_custom_channel_are_parsed_without_transport_allowlist(tmp_path, url):
    path = write_config(tmp_path, {
        "locations": [location()],
        "socketio": {"message_queue": url, "channel": "isolated-deployment"},
    })
    configuration = load_configuration(path)
    assert configuration.socketio == SocketIOSettings(url, "isolated-deployment")
    assert configuration.locations == load_locations(path)
    assert configuration.locations[0].base_path == tmp_path / "logs"


@pytest.mark.parametrize("section", [
    None, [], "redis://", True, {"unknown": True},
    {"message_queue": ""}, {"message_queue": " "}, {"message_queue": 123},
    {"message_queue": False}, {"message_queue": ["redis://"]},
    {"message_queue": "localhost:6379"}, {"message_queue": "redis://\nlocalhost"},
    {"message_queue": "redis://localhost\0"}, {"message_queue": " redis://localhost"},
    {"message_queue": "redis://", "channel": ""}, {"message_queue": "redis://", "channel": []},
    {"message_queue": "redis://", "channel": None},
    {"message_queue": "redis://", "channel": "bad\nchannel"},
    {"channel": "ignored"}, {"message_queue": None, "channel": "ignored"},
])
def test_invalid_queue_settings_fail_startup(tmp_path, section):
    with pytest.raises(ConfigurationError, match="socketio"):
        create_app(write_config(tmp_path, {"locations": [], "socketio": section}))


def test_queue_duplicate_keys_are_rejected(tmp_path):
    path = tmp_path / "duplicate.yaml"
    path.write_text(
        "locations: []\nsocketio:\n  message_queue: 'redis://'\n  message_queue: 'amqp://'\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigurationError, match="Duplicate YAML key"):
        load_configuration(path)


def test_queue_credentials_not_in_repr_or_validation_errors(tmp_path):
    url = "redis://user:private-password@localhost:6379/0"
    config = load_configuration(write_config(tmp_path, {
        "locations": [], "socketio": {"message_queue": url},
    }))
    assert "private-password" not in repr(config)
    with pytest.raises(ConfigurationError) as error:
        load_configuration(write_config(tmp_path, {
            "locations": [], "socketio": {"message_queue": url + "\n"},
        }))
    assert "private-password" not in str(error.value)
