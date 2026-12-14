from dataclasses import replace
import gzip
import re

import pytest
import yaml

from log_view_web import create_app, routes
from log_view_web.config import LogLocation, RolledFileRule
from log_view_web.file_sources import list_files, log_family


DATE_PATTERN = r"(?P<stem>.+)\.\d{4}-\d{2}-\d{2}(?:[T_-]\d{2}(?:[-:]?\d{2}){2})?(?:\.\d+)?\.log(?:\.gz|\.tar\.gz)?"
NUMBER_PATTERN = r"(?P<base>.+\.log)\.\d+(?:\.gz|\.tar\.gz)?"
LINE = b"2026-04-10T15:31:35,693 [worker] INFO example.Logger - rolled"


@pytest.fixture()
def rolled(tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "app.log").write_bytes(LINE)
    config = tmp_path / "locations.yaml"
    config.write_text(yaml.safe_dump({"locations": [{
        "id": "logs", "base_path": "logs", "selectors": [r".*\.log"],
        "rolled_files": [
            {"pattern": DATE_PATTERN, "log_file": r"\g<stem>.log"},
            {"pattern": NUMBER_PATTERN, "log_file": r"\g<base>"},
        ],
    }]}), encoding="utf-8")
    app = create_app(config)
    return app, logs, config


@pytest.mark.parametrize("name,expected", [
    ("product-information.2026-11-10.log.gz", "product-information.log"),
    ("Customer Pick List Refresh NA.2026-11-09.log.gz", "Customer Pick List Refresh NA.log"),
    ("app.2026-11-10.log", "app.log"),
    ("app.2026-11-10T153135.log.gz", "app.log"),
    ("app.2026-11-10_15-31-35.2.log.tar.gz", "app.log"),
    ("app.2026-11-10-153135.10.log", "app.log"),
    ("app.log.1", "app.log"),
    ("app.log.2.gz", "app.log"),
    ("app.log.10.tar.gz", "app.log"),
])
def test_naming_schemes(rolled, name, expected):
    app, _, _ = rolled
    assert log_family(app.config["LOG_LOCATIONS"][0], name) == expected


def test_groups_rolls_once_with_natural_order_and_missing_parents(rolled):
    app, logs, _ = rolled
    names = ["app.log.10.gz", "app.log.2.gz", "app.2026-11-10.log",
             "app.2026-11-09.log.gz", "orphan.log.1.gz"]
    for name in names:
        (logs / name).write_bytes(b"data")
    (logs / "app.log.99.gz").mkdir()
    (logs / "skip.txt").write_bytes(b"private")
    location = app.config["LOG_LOCATIONS"][0]
    # Overlapping rules must not duplicate children.
    app.config["LOG_LOCATIONS"] = (replace(location, rolled_files=location.rolled_files * 2),)
    response = app.test_client().get("/api/locations")
    assert response.status_code == 200
    groups = response.json["locations"][0]["files"]
    assert [file["name"] for file in groups] == ["app.log", "orphan.log"]
    assert [file["name"] for file in groups[0]["rolled_files"]] == [
        "app.2026-11-09.log.gz", "app.2026-11-10.log", "app.log.2.gz", "app.log.10.gz",
    ]
    assert groups[1] == {"name": "orphan.log", "size": None,
                         "rolled_files": [{"name": "orphan.log.1.gz", "size": 4}]}
    (logs / "app.log.2.gz").unlink()
    files = app.test_client().get("/api/locations").json["locations"][0]["files"]
    assert len(files[0]["rolled_files"]) == 3


def test_tomcat_cross_extension_and_dated_only_families(tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    for name in (
        "catalina.out",
        "catalina.2026-12-07.log",
        "localhost.2026-12-07.log",
        "localhost_access_log.2026-12-07.txt",
        "localhost_access_log.2026-12-08.txt",
    ):
        (logs / name).write_bytes(b"data")
    location = LogLocation(
        id="tomcat",
        name="Tomcat",
        base_path=logs,
        selectors=(
            re.compile(r"catalina\.out"),
            re.compile(r"localhost\.log"),
            re.compile(r"localhost_access_log\.txt"),
        ),
        rolled_files=(
            RolledFileRule(re.compile(r"catalina\.\d{4}-\d{2}-\d{2}\.log"), "catalina.out"),
            RolledFileRule(re.compile(r"localhost\.\d{4}-\d{2}-\d{2}\.log"), "localhost.log"),
            RolledFileRule(
                re.compile(r"localhost_access_log\.\d{4}-\d{2}-\d{2}\.txt"),
                "localhost_access_log.txt",
            ),
        ),
    )

    files = list_files(location)

    assert [file.name for file in files] == [
        "catalina.out",
        "localhost.log",
        "localhost_access_log.txt",
    ]
    assert files[0].size == 4
    assert [file.name for file in files[0].rolled_files] == ["catalina.2026-12-07.log"]
    assert files[1].size is None
    assert [file.name for file in files[1].rolled_files] == ["localhost.2026-12-07.log"]
    assert files[2].size is None
    assert [file.name for file in files[2].rolled_files] == [
        "localhost_access_log.2026-12-07.txt",
        "localhost_access_log.2026-12-08.txt",
    ]


def test_unselected_parent_does_not_allow_rolls(rolled):
    app, logs, _ = rolled
    (logs / "private.log.1.gz").write_bytes(gzip.compress(b"private"))
    location = app.config["LOG_LOCATIONS"][0]
    app.config["LOG_LOCATIONS"] = (replace(location, selectors=(re.compile(r"app\.log"),)),)
    client = app.test_client()
    assert client.get("/api/locations").json["locations"][0]["files"] == [
        {"name": "app.log", "size": len(LINE)},
    ]
    assert client.post("/api/locations/logs/log", json={"filename": "private.log.1.gz"}).status_code == 404


@pytest.mark.parametrize("target", ["../outside.log", r"..\outside.log", "C:outside.log", "bad\0.log",
                                   "app.log.1.gz", "other.log.2.gz"])
def test_unsafe_or_chained_mapping_reports_errors(rolled, target):
    app, logs, _ = rolled
    (logs / "app.log.1.gz").write_bytes(gzip.compress(b"data"))
    location = app.config["LOG_LOCATIONS"][0]
    rule = RolledFileRule(re.compile(r"(?P<base>.+\.log)\.\d+\.gz"), target.replace("\\", r"\\"))
    app.config["LOG_LOCATIONS"] = (replace(location, rolled_files=(rule,)),)
    client = app.test_client()
    listing = client.get("/api/locations").json["locations"][0]
    assert listing["error"]
    assert listing["files"] == []
    assert client.post("/api/locations/logs/log", json={"filename": "app.log.1.gz"}).status_code == 400


def test_load_rolls_shares_parent_settings_and_preserves_on_failure(rolled):
    app, logs, config = rolled
    (logs / "app.log.1.gz").write_bytes(gzip.compress(LINE))
    (logs / "app.2026-11-10.log").write_bytes(LINE)
    client = app.test_client()
    endpoint = "/api/locations/logs/log"
    response = client.post(endpoint, json={
        "filename": "app.log", "parser_format": "without_database", "line_buffer_size": 7,
    })
    assert response.status_code == 200
    for filename in ("app.log.1.gz", "app.2026-11-10.log"):
        response = client.post(endpoint, json={"filename": filename})
        assert response.status_code == 200
        assert response.json["parser_format"] == "without_database"
        assert response.json["line_buffer_size"] == 7
        assert response.json["lines"][0]["parsed"]["message"] == "rolled"
    previous = routes._current_view
    (logs / "app.log.1.gz").write_bytes(b"broken")
    response = client.post(endpoint, json={"filename": "app.log.1.gz", "parser_format": "default"})
    assert response.status_code == 400
    assert routes._current_view is previous
    (logs / "app.log.1.gz").write_bytes(gzip.compress(LINE))
    restarted = create_app(config).test_client()
    assert restarted.post(endpoint, json={"filename": "app.log.1.gz"}).json["parser_format"] == "without_database"
    assert restarted.post(endpoint, json={"filename": "app.log.1.gz", "parser_format": "default"}).status_code == 200
    assert restarted.post(endpoint, json={"filename": "app.log"}).json["parser_format"] == "default"
    (logs / "app.log").unlink()
    assert restarted.post(endpoint, json={"filename": "app.log.1.gz"}).status_code == 200
    assert restarted.post(endpoint, json={"filename": "app.log"}).status_code == 404


def test_roll_load_revalidates_and_cannot_traverse(rolled):
    app, logs, _ = rolled
    (logs / "app.log.1.gz").write_bytes(gzip.compress(LINE))
    client = app.test_client()
    assert list_files(app.config["LOG_LOCATIONS"][0])[0].rolled_files
    (logs / "app.log.1.gz").unlink()
    assert client.post("/api/locations/logs/log", json={"filename": "app.log.1.gz"}).status_code == 404
    assert client.post("/api/locations/logs/log", json={"filename": "../app.log.1.gz"}).status_code == 400
