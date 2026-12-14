from io import BytesIO

import pytest

from log_view_web import create_app


@pytest.fixture()
def client():
    app = create_app()
    app.config.update(TESTING=True)
    return app.test_client()


def test_upload_returns_api_contract(client):
    response = client.post(
        "/api/log",
        data={"file": (BytesIO(b"first line\nsecond line"), "application.log")},
    )

    assert response.status_code == 200
    assert response.get_json() == {
        "filename": "application.log",
        "filter_context": {"file": {"kind": "upload", "key": "application.log"}, "family": None},
        "parser_format": "default",
        "parser_fields": ["date_time", "level", "message", "thread", "class_name", "database"],
        "line_buffer_size": 10000,
        "lines": [
            {"number": 1, "text": "first line", "parsed": None},
            {"number": 2, "text": "second line", "parsed": None},
        ],
        "truncated": False,
        "total_lines": 2,
    }


def test_upload_requires_file(client):
    response = client.post("/api/log")

    assert response.status_code == 400
    assert response.get_json() == {
        "error": "Select a plain-text log file to load."
    }


def test_upload_rejects_non_utf8_content(client):
    response = client.post(
        "/api/log",
        data={"file": (BytesIO(b"\xff\xfe"), "binary.log")},
    )

    assert response.status_code == 400
    assert response.get_json() == {
        "error": "The selected file is not valid UTF-8 text."
    }


def test_upload_includes_parsed_fields(client):
    text = (
        "2026-12-01T04:55:01,238 [worker-1] WARN "
        "example.Service (Applications) - Slow response"
    )

    response = client.post(
        "/api/log",
        data={"file": (BytesIO(text.encode()), "application.log")},
    )

    assert response.status_code == 200
    assert response.get_json()["lines"][0]["parsed"] == {
        "date_time": "2026-12-01T04:55:01,238",
        "thread": "worker-1",
        "level": "WARN",
        "class_name": "example.Service",
        "database": "Applications",
        "message": "Slow response",
    }


def test_local_location_files_endpoint(tmp_path):
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    (log_dir / "service.log").write_text("line 1\nline 2\n", encoding="utf-8")

    yaml_content = f"""
locations:
  - id: local-node
    name: Local Node
    base_path: {log_dir}
    selectors:
      - ".*\\\\.log"
"""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml_content, encoding="utf-8")
    app = create_app(config_file)
    client = app.test_client()

    resp = client.get("/api/locations")
    assert resp.status_code == 200
    locations = resp.json["locations"]
    assert len(locations) == 1
    assert locations[0]["id"] == "local-node"
    assert locations[0]["is_remote"] is False
    assert len(locations[0]["files"]) == 1
    assert locations[0]["files"][0]["name"] == "service.log"
    assert locations[0]["error"] is None

    files_resp = client.get("/api/locations/local-node/files")
    assert files_resp.status_code == 200
    assert files_resp.json["id"] == "local-node"
    assert len(files_resp.json["files"]) == 1
    assert files_resp.json["files"][0]["name"] == "service.log"
    assert files_resp.json["error"] is None

    log_resp = client.post("/api/locations/local-node/log", json={"filename": "service.log"})
    assert log_resp.status_code == 200
    assert log_resp.json["location"] == {"id": "local-node", "name": "Local Node"}
