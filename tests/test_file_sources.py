from io import BytesIO
from dataclasses import asdict, replace
import os
from pathlib import Path
import stat

import pytest
import yaml

from log_view_web import create_app, routes
from log_view_web.settings import FileIdentity


@pytest.fixture()
def source(tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "app.log").write_text(
        "2026-12-01T04:55:01,238 [worker] WARN example.Service (db) - Slow\nplain",
        encoding="utf-8-sig",
    )
    (logs / "server.log.1").write_text("rotated", encoding="utf-8")
    (logs / "skip.txt").write_text("private", encoding="utf-8")
    (logs / "nested.log").mkdir()
    (logs / "nested.log" / "child.log").write_text("not recursive", encoding="utf-8")
    (tmp_path / "secret.log").write_text("outside", encoding="utf-8")
    path = tmp_path / "settings.yaml"
    path.write_text(yaml.safe_dump({"locations": [
        {"id": "app", "name": "Application", "base_path": "logs",
         "selectors": [r".*\.log", r"app\.log", r"server\.log\.\d+"]},
        {"id": "missing", "base_path": "missing", "selectors": [".*"]},
    ]}), encoding="utf-8")
    app = create_app(path)
    app.config["TESTING"] = True
    return app.test_client(), logs


def test_listing_contract_and_refresh(source):
    client, logs = source
    response = client.get("/api/locations")
    assert response.status_code == 200
    first, missing = response.json["locations"]
    assert first == {
        "id": "app", "name": "Application", "base_path": str(logs), "error": None,
        "is_remote": False,
        "files": [
            {"name": "app.log", "size": (logs / "app.log").stat().st_size},
            {"name": "server.log.1", "size": 7},
        ],
    }
    assert missing["id"] == "missing"
    assert missing["error"]
    assert missing["files"] == []
    (logs / "app.log").unlink()
    (logs / "new.log").write_bytes(b"new")
    assert [item["name"] for item in client.get("/api/locations").json["locations"][0]["files"]] == [
        "new.log", "server.log.1",
    ]


def test_load_reuses_upload_contract_and_parser(source):
    client, logs = source
    response = client.post("/api/locations/app/log", json={"filename": "app.log"})
    upload = client.post("/api/log", data={
        "file": (BytesIO((logs / "app.log").read_bytes()), "app.log"),
    })
    assert response.status_code == 200
    assert response.json == {
        **upload.json, "filename": str(logs / "app.log"),
        "live": True,
        "location": {"id": "app", "name": "Application"},
        "filter_context": response.json["filter_context"],
    }
    identity = asdict(FileIdentity.server(logs / "app.log"))
    assert response.json["filter_context"] == {"file": identity, "family": identity}
    assert response.json["lines"][0]["parsed"]["level"] == "WARN"
    assert response.json["lines"][1]["parsed"] is None
    assert response.json["total_lines"] == 2


@pytest.mark.parametrize("payload", [
    None, [], {}, {"filename": None}, {"filename": 1}, {"filename": ""},
    {"filename": "."}, {"filename": ".."}, {"filename": "../secret.log"},
    {"filename": r"..\secret.log"}, {"filename": r"C:\logs\app.log"},
    {"filename": "/secret.log"}, {"filename": "app.log:stream"},
    {"filename": "app.log\0"}, {"filename": "app.log."},
    {"filename": "app.log "}, {"filename": "app.log", "base_path": ".."},
])
def test_rejects_invalid_requests_and_paths(source, payload):
    client, _ = source
    response = client.post("/api/locations/app/log", json=payload)
    assert response.status_code == 400
    assert "error" in response.json


@pytest.mark.parametrize("location_id,filename", [
    ("unknown", "app.log"), ("app", "missing.log"),
    ("app", "skip.txt"), ("app", "nested.log"), ("missing", "app.log"),
])
def test_unknown_nonmatching_missing_and_directory_files(source, location_id, filename):
    client, _ = source
    response = client.post(f"/api/locations/{location_id}/log", json={"filename": filename})
    assert response.status_code == 404
    assert "error" in response.json


def test_invalid_utf8_and_removed_file_preserve_current_view(source):
    client, logs = source
    client.post("/api/locations/app/log", json={"filename": "app.log"})
    previous = routes._current_view
    (logs / "bad.log").write_bytes(b"\xff")
    response = client.post("/api/locations/app/log", json={"filename": "bad.log"})
    assert response.status_code == 400
    assert "UTF-8" in response.json["error"]
    assert routes._current_view is previous
    (logs / "app.log").unlink()
    assert client.post("/api/locations/app/log", json={"filename": "app.log"}).status_code == 404
    assert routes._current_view is previous


def test_buffer_counts_all_lines_and_empty_file(source):
    client, logs = source
    (logs / "large.log").write_bytes(b"line\n" * 10001)
    response = client.post("/api/locations/app/log", json={"filename": "large.log"})
    assert response.status_code == 200
    assert len(response.json["lines"]) == 10000
    assert response.json["total_lines"] == 10001
    assert response.json["truncated"] is True
    assert response.json["lines"][0]["number"] == 2
    assert response.json["lines"][-1]["number"] == 10001
    (logs / "empty.log").write_bytes(b"")
    response = client.post("/api/locations/app/log", json={"filename": "empty.log"})
    assert response.json["lines"] == []
    assert response.json["total_lines"] == 0
    assert response.json["truncated"] is False


def test_permission_failures_are_visible(source, monkeypatch):
    client, _ = source
    def denied(*args):
        raise PermissionError("denied")
    monkeypatch.setattr(routes, "list_files", denied)
    assert all(item["error"] for item in client.get("/api/locations").json["locations"])
    monkeypatch.setattr(routes, "read_log_path", denied)
    response = client.post("/api/locations/app/log", json={"filename": "app.log"})
    assert response.status_code == 400
    assert "permissions" in response.json["error"]


def test_symlinks_are_not_listed_or_loaded(source):
    client, logs = source
    try:
        (logs / "link.log").symlink_to(logs.parent / "secret.log")
    except OSError as error:
        if getattr(error, "winerror", None) == 1314:
            pytest.skip("Creating symlinks requires Windows developer mode or privileges.")
        raise
    assert "link.log" not in [
        item["name"] for item in client.get("/api/locations").json["locations"][0]["files"]
    ]
    assert client.post("/api/locations/app/log", json={"filename": "link.log"}).status_code == 404


def test_resolved_path_outside_base_is_rejected(source, monkeypatch):
    client, logs = source
    original = Path.resolve
    def redirected(path, *args, **kwargs):
        if path == logs / "app.log":
            return logs.parent / "secret.log"
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, "resolve", redirected)
    assert client.post("/api/locations/app/log", json={"filename": "app.log"}).status_code == 404


def test_symlink_metadata_is_rejected_without_following_target(source, monkeypatch):
    client, logs = source
    original = Path.lstat
    def symlink_metadata(path, *args, **kwargs):
        if path == logs / "app.log":
            return os.stat_result((stat.S_IFLNK | 0o777, 0, 0, 1, 0, 0, 10, 0, 0, 0))
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, "lstat", symlink_metadata)
    files = client.get("/api/locations").json["locations"][0]["files"]
    assert [item["name"] for item in files] == ["server.log.1"]
    assert client.post("/api/locations/app/log", json={"filename": "app.log"}).status_code == 404


def test_same_filename_in_multiple_locations_loads_correct_source(source):
    client, logs = source
    second = logs.parent / "second"
    second.mkdir()
    (second / "app.log").write_text("different source", encoding="utf-8")
    first = client.application.config["LOG_LOCATIONS"][0]
    client.application.config["LOG_LOCATIONS"] = (
        first, replace(first, id="second", name="Second", base_path=second),
    )
    listing = client.get("/api/locations").json["locations"]
    assert [item["id"] for item in listing] == ["app", "second"]
    assert listing[1]["files"] == [{"name": "app.log", "size": 16}]
    response = client.post("/api/locations/second/log", json={"filename": "app.log"})
    assert response.json["filename"] == str(second / "app.log")
    assert response.json["lines"][0]["text"] == "different source"


def test_empty_configuration(tmp_path):
    path = tmp_path / "settings.yaml"
    path.write_text("locations: []", encoding="utf-8")
    assert create_app(path).test_client().get("/api/locations").json == {"locations": []}
