from contextlib import closing
from io import BytesIO
from pathlib import Path
import sqlite3

import pytest
import yaml

from log_view_web import create_app, routes
from log_view_web.settings import FileIdentity, FileSettings, SettingsError, SettingsStore


ALTERNATIVE_LINE = (
    "2026-04-10T15:31:35,693 [obsidian-job-runner-1] INFO  "
    "example.jobs.RefreshJob.SysOut - message"
)


@pytest.fixture()
def configured(tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "app.log").write_text(ALTERNATIVE_LINE, encoding="utf-8")
    config = tmp_path / "settings.yaml"
    config.write_text(yaml.safe_dump({"locations": [
        {"id": "logs", "base_path": "logs", "selectors": [r".*\.log"]},
    ]}), encoding="utf-8")
    return config, logs


def load(client, **extra):
    return client.post("/api/locations/logs/log", json={"filename": "app.log", **extra})


def upload(client, name="app.log", **extra):
    return client.post("/api/log", data={
        "file": (BytesIO(ALTERNATIVE_LINE.encode()), name), **extra,
    })


def test_store_persists_overrides_and_reset_without_log_content(tmp_path):
    path = tmp_path / "nested" / "settings.sqlite3"
    store = SettingsStore(path)
    store.initialize()
    identity = FileIdentity.upload("app.log")
    assert store.get_format(identity) == "default"
    store.save_format(identity, "without_database")
    restarted = SettingsStore(path)
    restarted.initialize()
    assert restarted.get_format(identity) == "without_database"
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT * FROM file_settings").fetchall() == [
            ("upload", "app.log", "without_database", None),
        ]
    restarted.save_format(identity, "default")
    assert store.get_format(identity) == "default"
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT count(*) FROM file_settings").fetchone()[0] == 0


def test_store_persists_buffer_override_and_migrates_existing_database(tmp_path):
    path = tmp_path / "settings.sqlite3"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""
            CREATE TABLE file_settings (
                source_kind TEXT NOT NULL,
                source_key TEXT NOT NULL,
                parser_format TEXT NOT NULL,
                PRIMARY KEY (source_kind, source_key)
            )
        """)
        db.execute("INSERT INTO file_settings VALUES ('upload', 'legacy.log', 'default')")
    store = SettingsStore(path)
    store.initialize()
    legacy = FileIdentity.upload("legacy.log")
    assert store.get_file_settings(legacy, 200) == FileSettings("default", 200)
    store.save_file_settings(legacy, FileSettings("without_database", 75), 200)
    assert store.get_file_settings(legacy, 200) == FileSettings("without_database", 75)
    assert SettingsStore(path).get_file_settings(legacy, 500).line_buffer_size == 75
    store.save_file_settings(legacy, FileSettings("default", 500), 500)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT count(*) FROM file_settings").fetchone()[0] == 0


def test_file_identities_are_isolated_and_queries_are_parameterized(tmp_path):
    store = SettingsStore(tmp_path / "settings.sqlite3")
    store.initialize()
    first = FileIdentity.server(tmp_path / "first" / "app.log")
    second = FileIdentity.server(tmp_path / "second" / "app.log")
    upload_file = FileIdentity.upload(r"C:\fakepath\app.log")
    store.save_format(first, "without_database")
    assert store.get_format(second) == "default"
    assert store.get_format(upload_file) == "default"
    assert upload_file == FileIdentity.upload("app.log")
    injected = FileIdentity.upload("'; DROP TABLE file_settings; --.log")
    store.save_format(injected, "without_database")
    assert store.get_format(first) == "without_database"
    assert store.get_format(injected) == "without_database"


def test_default_database_path_and_explicit_override(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("LOG_VIEW_WEB_DATABASE")
    app = create_app()
    assert app.extensions["settings_store"].path == tmp_path / "instance" / "settings.sqlite3"
    other = tmp_path / "other.sqlite3"
    assert create_app(database_path=other).extensions["settings_store"].path == other


def test_startup_rejects_corrupt_database_and_unwritable_parent(tmp_path):
    corrupt = tmp_path / "corrupt.sqlite3"
    corrupt.write_bytes(b"not a database")
    with pytest.raises(SettingsError, match="initialize"):
        create_app(database_path=corrupt)
    with pytest.raises(SettingsError, match="initialize"):
        create_app(database_path=corrupt / "child.sqlite3")


def test_corrupt_saved_format_reports_error(tmp_path):
    store = SettingsStore(tmp_path / "settings.sqlite3")
    store.initialize()
    with closing(sqlite3.connect(store.path)) as db, db:
        db.execute(
            "INSERT INTO file_settings VALUES ('upload', 'app.log', 'unknown', NULL)"
        )
    with pytest.raises(SettingsError, match="read"):
        store.get_format(FileIdentity.upload("app.log"))


def test_server_format_persists_across_app_restart_and_resets(configured):
    config, _ = configured
    client = create_app(config).test_client()
    initial = load(client)
    assert initial.status_code == 200
    assert initial.json["parser_format"] == "default"
    assert initial.json["lines"][0]["parsed"] is None
    response = load(client, parser_format="without_database")
    assert response.status_code == 200
    assert response.json["parser_format"] == "without_database"
    assert response.json["lines"][0]["parsed"]["database"] is None
    restarted = create_app(config).test_client()
    assert load(restarted).json == response.json
    assert load(restarted, parser_format="default").json == initial.json
    assert load(create_app(config).test_client()).json == initial.json


def test_yaml_default_and_file_buffer_override_are_applied(configured):
    config, logs = configured
    (logs / "app.log").write_text("one\ntwo\nthree\nfour\n", encoding="utf-8")
    data = yaml.safe_load(config.read_text(encoding="utf-8"))
    data["line_buffer_size"] = 2
    config.write_text(yaml.safe_dump(data), encoding="utf-8")
    client = create_app(config).test_client()
    initial = load(client)
    assert initial.json["line_buffer_size"] == 2
    assert [line["text"] for line in initial.json["lines"]] == ["three", "four"]
    override = load(client, line_buffer_size=3)
    assert override.status_code == 200
    assert override.json["line_buffer_size"] == 3
    assert len(override.json["lines"]) == 3
    restarted = create_app(config).test_client()
    assert load(restarted).json["line_buffer_size"] == 3
    reset = load(restarted, line_buffer_size=2)
    assert reset.json["line_buffer_size"] == 2
    assert load(create_app(config).test_client()).json["line_buffer_size"] == 2


@pytest.mark.parametrize("value", [None, True, 0, -1, 1.5, "bad", 1_000_001])
def test_invalid_file_buffer_size_is_rejected(configured, value):
    config, _ = configured
    client = create_app(config).test_client()
    response = load(client, line_buffer_size=value)
    assert response.status_code == 400
    assert "Line buffer size" in response.json["error"]
    assert load(client).json["line_buffer_size"] == 10000


def test_upload_format_persists_and_does_not_change_server_file(configured):
    config, _ = configured
    client = create_app(config).test_client()
    assert upload(client).json["parser_format"] == "default"
    response = upload(client, parser_format="without_database")
    assert response.status_code == 200
    assert response.json["lines"][0]["parsed"]["database"] is None
    restarted = create_app(config).test_client()
    assert upload(restarted).json["parser_format"] == "without_database"
    assert upload(restarted, name="other.log").json["parser_format"] == "default"
    assert load(restarted).json["parser_format"] == "default"
    assert upload(restarted, parser_format="default").json["parser_format"] == "default"
    assert upload(create_app(config).test_client()).json["parser_format"] == "default"


@pytest.mark.parametrize("value", ["", "unknown", None, [], {}])
def test_invalid_format_does_not_change_settings_or_current_view(configured, value):
    config, _ = configured
    app = create_app(config)
    client = app.test_client()
    load(client, parser_format="without_database")
    previous = routes._current_view
    response = load(client, parser_format=value)
    assert response.status_code == 400
    assert "supported parser" in response.json["error"]
    assert routes._current_view is previous
    assert load(client).json["parser_format"] == "without_database"


@pytest.mark.parametrize("value", ["", "unknown"])
def test_invalid_upload_format_is_rejected(configured, value):
    config, _ = configured
    client = create_app(config).test_client()
    assert upload(client, parser_format=value).status_code == 400
    assert upload(client).json["parser_format"] == "default"


def test_failed_read_does_not_save_format(configured):
    config, logs = configured
    app = create_app(config)
    client = app.test_client()
    load(client)
    previous = routes._current_view
    (logs / "app.log").write_bytes(b"\xff")
    assert load(client, parser_format="without_database").status_code == 400
    assert routes._current_view is previous
    identity = FileIdentity.server(logs / "app.log")
    assert app.extensions["settings_store"].get_format(identity) == "default"
    response = client.post("/api/log", data={
        "file": (BytesIO(b"\xff"), "bad.log"), "parser_format": "without_database",
    })
    assert response.status_code == 400
    assert app.extensions["settings_store"].get_format(FileIdentity.upload("bad.log")) == "default"
    (logs / "app.log").unlink()
    assert load(client, parser_format="without_database").status_code == 404
    assert app.extensions["settings_store"].get_format(identity) == "default"


def test_database_write_failure_preserves_saved_format_and_current_view(configured, monkeypatch):
    config, logs = configured
    app = create_app(config)
    client = app.test_client()
    load(client, parser_format="without_database")
    previous = routes._current_view
    original_connect = sqlite3.connect
    def readonly_connect(path, **kwargs):
        if Path(path) != app.extensions["settings_store"].path:
            return original_connect(path, **kwargs)
        return original_connect(Path(path).as_uri() + "?mode=ro", uri=True)
    with monkeypatch.context() as patch:
        patch.setattr(sqlite3, "connect", readonly_connect)
        response = load(client, parser_format="default")
        assert response.status_code == 503
        assert "Could not save" in response.json["error"]
        assert routes._current_view is previous
        assert upload(client, parser_format="without_database").status_code == 503
        assert routes._current_view is previous
    identity = FileIdentity.server(logs / "app.log")
    assert app.extensions["settings_store"].get_format(identity) == "without_database"


def test_database_read_failure_returns_json_not_default(configured, monkeypatch):
    config, _ = configured
    client = create_app(config).test_client()
    load(client)
    previous = routes._current_view
    original_connect = sqlite3.connect
    def failed_connect(path, **kwargs):
        if Path(path) == client.application.extensions["settings_store"].path:
            raise sqlite3.OperationalError("locked")
        return original_connect(path, **kwargs)
    monkeypatch.setattr(sqlite3, "connect", failed_connect)
    for response in (load(client), upload(client)):
        assert response.status_code == 503
        assert "Could not read" in response.json["error"]
    assert routes._current_view is previous


def test_parser_formats_contract(configured):
    config, _ = configured
    response = create_app(config).test_client().get("/api/parser-formats")
    assert response.status_code == 200
    assert response.json == {"formats": [
        {"id": "default", "name": "Default (with database)"},
        {"id": "without_database", "name": "Without database"},
        {"id": "with_transaction_id", "name": "With transaction ID"},
    ]}
