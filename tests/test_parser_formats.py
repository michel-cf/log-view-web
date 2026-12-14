from contextlib import closing
import gzip
from io import BytesIO
import sqlite3
import tarfile

import pytest
import yaml

from log_view_web import create_app, routes
from log_view_web.log_parser import (
    PARSER_FORMATS,
    parser_definition,
    parse_log_line,
    suggest_timestamp_format,
)
from log_view_web.settings import FileIdentity, SettingsStore


TEXT = "2026/05/27 13:12:04,014 CEST [worker] INFO example.Logger - hello"
DEFINITION = {
    "name": "European timestamp",
    "pattern": (
        r"(?P<date_time>\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2},\d+ CEST) "
        r"\[(?P<thread>[^]]+)\] (?P<level>\w+) (?P<class_name>\S+) - (?P<message>.*)"
    ),
    "timestamp_format": "%Y/%m/%d %H:%M:%S,%f CEST",
}


@pytest.fixture()
def app(tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "app.log").write_text(TEXT, encoding="utf-8")
    (logs / "app.log.1").write_text(TEXT, encoding="utf-8")
    config = tmp_path / "locations.yaml"
    config.write_text(yaml.safe_dump({"locations": [{
        "id": "logs", "base_path": "logs", "selectors": [r".*\.log"],
        "rolled_files": [{"pattern": r"(?P<base>.+\.log)\.\d+", "log_file": r"\g<base>"}],
    }]}), encoding="utf-8")
    return create_app(config)


def test_migration_seeds_three_definitions_without_changing_old_file_preferences(tmp_path):
    path = tmp_path / "legacy.sqlite3"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""
            CREATE TABLE file_settings (
                source_kind TEXT, source_key TEXT, parser_format TEXT,
                PRIMARY KEY (source_kind, source_key)
            )
        """)
        db.execute("INSERT INTO file_settings VALUES ('upload', 'app.log', 'without_database')")
    store = SettingsStore(path)
    store.initialize()
    store.initialize()
    assert store.get_format(FileIdentity.upload("app.log")) == "without_database"
    assert len(store.list_parsers()) == 3
    for original in PARSER_FORMATS:
        assert store.get_parser(original.id).to_dict() == original.to_dict()
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT count(*) FROM parser_formats").fetchone()[0] == 3


def test_migration_fills_timestamp_format_only_for_untouched_built_in_parsers(tmp_path):
    path = tmp_path / "legacy.sqlite3"
    default, without_database, _ = PARSER_FORMATS
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""
            CREATE TABLE parser_formats (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL COLLATE NOCASE UNIQUE,
                pattern TEXT NOT NULL,
                timestamp_format TEXT NOT NULL
            )
        """)
        db.executemany("INSERT INTO parser_formats VALUES (?, ?, ?, '')", [
            (default.id, default.name, default.pattern.pattern),
            (without_database.id, without_database.name, without_database.pattern.pattern + " "),
        ])
    store = SettingsStore(path)
    store.initialize()
    assert store.get_parser(default.id).timestamp_format == "%Y-%m-%dT%H:%M:%S,%f"
    assert store.get_parser(without_database.id).timestamp_format == ""


def test_create_clone_edit_and_restart_preserve_original_and_stable_id(app):
    client = app.test_client()
    original = client.get("/api/parser-formats/without_database").json
    cloned = {key: value for key, value in original.items() if key != "id"}
    cloned["name"] = "Cloned without database"
    response = client.post("/api/parser-formats", json=cloned)
    assert response.status_code == 201
    format_id = response.json["id"]
    assert format_id != original["id"]
    assert client.put(f"/api/parser-formats/{format_id}", json=DEFINITION).status_code == 200
    store = app.extensions["settings_store"]
    store.initialize()
    assert store.get_parser(format_id).to_dict() == {**DEFINITION, "id": format_id}
    assert client.get("/api/parser-formats/without_database").json == original
    assert client.get("/api/parser-formats").json["formats"][-1] == {
        "id": format_id, "name": DEFINITION["name"],
    }


def test_editing_seed_survives_restart(app):
    client = app.test_client()
    assert client.put("/api/parser-formats/default", json=DEFINITION).status_code == 200
    app.extensions["settings_store"].initialize()
    assert client.get("/api/parser-formats/default").json == {**DEFINITION, "id": "default"}
    response = client.post("/api/log", data={"file": (BytesIO(TEXT.encode()), "new.log")})
    assert response.json["lines"][0]["parsed"]["message"] == "hello"


def test_preview_is_normalized_and_does_not_save_or_change_current_view(app):
    client = app.test_client()
    previous = routes._current_view
    response = client.post("/api/parser-formats/preview", json={
        "parser": DEFINITION, "text": TEXT + "\r\nstack trace\r\n",
    })
    assert response.status_code == 200
    assert response.json["lines"] == [
        {"number": 1, "text": TEXT, "parsed": {
            "date_time": "2026-05-27T13:12:04,014",
            "thread": "worker", "level": "INFO", "class_name": "example.Logger",
            "message": "hello",
        }, "diagnostic": None},
        {"number": 2, "text": "stack trace", "parsed": None, "diagnostic": None},
    ]
    assert routes._current_view is previous
    assert len(client.get("/api/parser-formats").json["formats"]) == 3


@pytest.mark.parametrize("filename", ["custom.log", "custom.log.gz", "custom.tar.gz", "custom.tgz"])
def test_custom_format_uploads_archives_and_saved_preferences(app, filename):
    client = app.test_client()
    format_id = client.post("/api/parser-formats", json=DEFINITION).json["id"]
    content = (TEXT + "\n    at example.trace").encode()
    if filename.endswith((".tar.gz", ".tgz")):
        stream = BytesIO()
        with tarfile.open(fileobj=stream, mode="w:gz") as archive:
            member = tarfile.TarInfo("custom.log")
            member.size = len(content)
            archive.addfile(member, BytesIO(content))
        content = stream.getvalue()
    elif filename.endswith(".gz"):
        content = gzip.compress(content)
    first = client.post("/api/log", data={
        "file": (BytesIO(content), filename), "parser_format": format_id,
    })
    assert first.status_code == 200
    assert first.json["parser_format"] == format_id
    assert first.json["lines"][0]["parsed"]["date_time"] == "2026-05-27T13:12:04,014"
    assert first.json["lines"][1]["parsed"] is None
    second = client.post("/api/log", data={"file": (BytesIO(content), filename)})
    assert second.json == first.json


def test_server_family_uses_custom_definition_and_global_edits(app):
    client = app.test_client()
    format_id = client.post("/api/parser-formats", json=DEFINITION).json["id"]
    response = client.post("/api/locations/logs/log", json={
        "filename": "app.log.1", "parser_format": format_id,
    })
    assert response.status_code == 200
    assert response.json["lines"][0]["parsed"]["message"] == "hello"
    edited = {**DEFINITION, "pattern": DEFINITION["pattern"].replace("(?P<message>.*)", "h(?P<message>.*)")}
    assert client.put(f"/api/parser-formats/{format_id}", json=edited).status_code == 200
    for filename in ("app.log", "app.log.1"):
        result = client.post("/api/locations/logs/log", json={"filename": filename})
        assert result.json["parser_format"] == format_id
        assert result.json["lines"][0]["parsed"]["message"] == "ello"


@pytest.mark.parametrize("change,error", [
    ({"name": ""}, "name"),
    ({"name": " "}, "name"),
    ({"name": "x" * 101}, "name"),
    ({"name": 42}, "name"),
    ({"pattern": "("}, "regular expression"),
    ({"pattern": "(" * 1000 + "(?P<message>.*)" + ")" * 1000}, "deeply nested"),
    ({"pattern": ""}, "regular expression"),
    ({"pattern": "(?P<thread>.*)"}, "message"),
    ({"pattern": "(?P<message>.*)"}, "date_time"),
    ({"timestamp_format": "%Q"}, "timestamp"),
    ({"timestamp_format": "%Y %Y"}, "timestamp"),
    ({"timestamp_format": None}, "Timestamp"),
])
def test_invalid_definitions_never_replace_existing_parser(app, change, error):
    client = app.test_client()
    before = client.get("/api/parser-formats/default").json
    for method, url in (
        ("post", "/api/parser-formats"),
        ("put", "/api/parser-formats/default"),
    ):
        response = getattr(client, method)(url, json={**DEFINITION, **change})
        assert response.status_code == 400
        assert error in response.json["error"]
    assert client.get("/api/parser-formats/default").json == before


def test_duplicate_name_and_unknown_id_report_errors(app):
    client = app.test_client()
    first = client.post("/api/parser-formats", json=DEFINITION)
    duplicate = client.post("/api/parser-formats", json={**DEFINITION, "name": " european TIMESTAMP "})
    assert duplicate.status_code == 400
    assert "already exists" in duplicate.json["error"]
    assert client.get("/api/parser-formats/missing").status_code == 404
    assert client.put("/api/parser-formats/missing", json=DEFINITION).status_code == 400
    assert client.get(f"/api/parser-formats/{first.json['id']}").json["name"] == DEFINITION["name"]


@pytest.mark.parametrize("text", ["x" * 100_001, "x\n" * 101, None, []])
def test_preview_limits_are_explicit(app, text):
    response = app.test_client().post("/api/parser-formats/preview", json={
        "parser": DEFINITION, "text": text,
    })
    assert response.status_code == 400
    assert "Test" in response.json["error"]


def test_preview_preserves_physical_lines_and_allows_custom_text(app):
    client = app.test_client()
    response = client.post("/api/parser-formats/preview", json={
        "parser": {"name": "Message only", "pattern": r"(?P<message>.*)", "timestamp_format": ""},
        "text": "first\vpart\r\n\rthird\n",
    })
    assert response.status_code == 200
    assert [line["text"] for line in response.json["lines"]] == ["first\vpart", "", "third"]


def test_optional_fields_alternatives_and_invalid_dates():
    parser = parser_definition({
        "name": "Flexible", "timestamp_format": "%d-%b-%Y %H:%M:%S.%f %z",
        "pattern": r"(?P<date_time>.+?) \| (?P<level>INFO|ERROR)(?: tx=(?P<transaction_id>\w+))? \| (?P<message>.*)",
    }, "custom")
    parsed = parse_log_line("27-May-2026 13:12:04.014123 +0200 | ERROR tx=abc | message", parser)
    assert parsed.date_time == "2026-05-27T13:12:04,014"
    assert parsed.to_dict()["transaction_id"] == "abc"
    assert "thread" not in parsed.to_dict()
    assert "class_name" not in parsed.to_dict()
    assert parse_log_line("31-Feb-2026 13:12:04.014 +0200 | INFO | message", parser) is None


def test_arbitrary_named_groups_become_custom_parser_fields():
    parser = parser_definition({
        "name": "Custom fields",
        "timestamp_format": "",
        "pattern": r"(?P<level>\w+) request=(?P<request_id>\S+) (?P<tenant>\S+) (?P<message>.*)",
    }, "custom")
    parsed = parse_log_line("INFO request=ABC-123 north message", parser)
    assert parser.fields == ("date_time", "level", "message", "request_id", "tenant")
    assert parsed.to_dict() == {
        "date_time": "",
        "level": "INFO",
        "message": "message",
        "request_id": "ABC-123",
        "tenant": "north",
    }


@pytest.mark.parametrize(("timestamp", "expected"), [
    ("2024-08-06T13:52:12,048", "%Y-%m-%dT%H:%M:%S,%f"),
    ("2024-08-06 13:52:12,048", "%Y-%m-%d %H:%M:%S,%f"),
    ("2024/08/06T13:52:12,048", "%Y/%m/%dT%H:%M:%S,%f"),
    ("2024/08/06 13:52:12,048", "%Y/%m/%d %H:%M:%S,%f"),
    ("2024-08-06T13:52:12", "%Y-%m-%dT%H:%M:%S"),
    ("2024-08-06 13:52:12", "%Y-%m-%d %H:%M:%S"),
    ("2024/08/06T13:52:12", "%Y/%m/%dT%H:%M:%S"),
    ("2024/08/06 13:52:12", "%Y/%m/%d %H:%M:%S"),
    ("06-08-2024 13:52:12,048", None),
    ("2024.08.06 13:52:12,048", None),
])
def test_suggest_timestamp_format_handles_supported_small_variations(timestamp, expected):
    assert suggest_timestamp_format(timestamp) == expected


def test_preview_distinguishes_timestamp_failure_from_regex_failure(app):
    line = (
        "2024-08-06 13:52:12,048 [Catalina-utility-2] INFO  "
        "com.carfey.jdk.run.BaseRunner v4.5.1 - Going to run VersionUpdater"
    )
    definition = {
        "name": "Versioned Java log",
        "pattern": (
            r"(?P<date_time>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3}) "
            r"\[(?P<thread>[^\]]+)\]\s+(?P<level>[A-Z]+)\s+"
            r"(?P<class_name>\S+)\s+v\d+\.\d+\.\d+\s+-\s+(?P<message>.*)"
        ),
        "timestamp_format": "%Y-%m-%dT%H:%M:%S,%f",
    }
    response = app.test_client().post("/api/parser-formats/preview", json={
        "parser": definition,
        "text": f"{line}\nplain text",
    })
    assert response.status_code == 200
    assert response.json["lines"] == [
        {
            "number": 1,
            "text": line,
            "parsed": None,
            "diagnostic": (
                'The line regular expression matched, but timestamp "2024-08-06 13:52:12,048" '
                'does not match Timestamp format "%Y-%m-%dT%H:%M:%S,%f".'
            ),
            "suggested_timestamp_format": "%Y-%m-%d %H:%M:%S,%f",
        },
        {"number": 2, "text": "plain text", "parsed": None, "diagnostic": None},
    ]


def test_expensive_regex_fails_explicitly_without_changing_view(app):
    client = app.test_client()
    definition = {"name": "Slow", "pattern": r"(?P<message>(a+)+)$", "timestamp_format": ""}
    format_id = client.post("/api/parser-formats", json=definition).json["id"]
    previous = routes._current_view
    text = "a" * 90_000 + "!"
    preview = client.post("/api/parser-formats/preview", json={"parser": definition, "text": text})
    assert preview.status_code == 400
    assert "50 ms" in preview.json["error"]
    response = client.post("/api/log", data={
        "file": (BytesIO(text.encode()), "slow.log"), "parser_format": format_id,
    })
    assert response.status_code == 400
    assert "50 ms" in response.json["error"]
    assert routes._current_view is previous
    assert app.extensions["settings_store"].get_format(FileIdentity.upload("slow.log")) == "default"


def test_definition_database_failure_is_explicit_and_does_not_change_view(app, monkeypatch):
    client = app.test_client()
    previous = routes._current_view
    original_connect = sqlite3.connect

    def readonly_connect(path, **kwargs):
        if path != app.extensions["settings_store"].path:
            return original_connect(path, **kwargs)
        return original_connect(path.as_uri() + "?mode=ro", uri=True)

    monkeypatch.setattr(sqlite3, "connect", readonly_connect)
    for response in (
        client.post("/api/parser-formats", json=DEFINITION),
        client.put("/api/parser-formats/default", json=DEFINITION),
    ):
        assert response.status_code == 503
        assert "Could not save" in response.json["error"]
    assert routes._current_view is previous
