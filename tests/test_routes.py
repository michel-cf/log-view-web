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
        "transaction_id": None,
        "message": "Slow response",
    }
