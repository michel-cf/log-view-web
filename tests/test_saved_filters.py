from copy import deepcopy
from io import BytesIO
import sqlite3

import pytest
import yaml

from log_view_web import create_app


TREE = {"operator": "OR", "children": [
    {"id": "first", "enabled": True, "field": "message", "operator": "contains",
     "value": "error", "children": [
         {"id": "child", "enabled": False, "field": "thread", "operator": "equals",
          "value": "worker", "children": []},
     ]},
]}


@pytest.fixture()
def filters_app(tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    for name in ("app.log", "app.log.1", "other.log"):
        (logs / name).write_text("error\nother", encoding="utf-8")
    config = tmp_path / "locations.yaml"
    config.write_text(yaml.safe_dump({"locations": [{
        "id": "logs", "base_path": "logs", "selectors": [r".*\.log"],
        "rolled_files": [{"pattern": r"(?P<base>.+\.log)\.\d+", "log_file": r"\g<base>"}],
    }]}), encoding="utf-8")
    return create_app(config), config


def definition(name="Errors", scope="all", **extra):
    return {"name": name, "scope": scope, "expression": deepcopy(TREE), **extra}


def test_crud_persists_tree_name_scope_and_stable_id(filters_app):
    app, config = filters_app
    client = app.test_client()
    assert client.get("/api/saved-filters").json == {"filters": []}
    created = client.post("/api/saved-filters", json=definition("  Errors  "))
    assert created.status_code == 201
    saved = created.json
    assert saved["name"] == "Errors"
    assert saved["target"] is None
    assert saved["expression"] == TREE
    endpoint = f"/api/saved-filters/{saved['id']}"
    restarted = create_app(config).test_client()
    assert restarted.get("/api/saved-filters").json == {"filters": [saved]}
    edited = definition("Renamed")
    edited["expression"]["children"][0]["value"] = "warning"
    updated = restarted.put(endpoint, json=edited)
    assert updated.status_code == 200
    assert updated.json["id"] == saved["id"]
    assert updated.json["expression"] == edited["expression"]
    assert restarted.delete(endpoint).status_code == 200
    assert client.get("/api/saved-filters").json == {"filters": []}
    assert client.delete(endpoint).status_code == 404
    assert client.put(endpoint, json=edited).status_code == 404


def test_file_family_and_upload_targets(filters_app):
    app, _ = filters_app
    client = app.test_client()
    source = {"locationId": "logs", "filename": "app.log.1"}
    roll = client.post("/api/locations/logs/log", json={"filename": "app.log.1"}).json["filter_context"]
    main = client.post("/api/locations/logs/log", json={"filename": "app.log"}).json["filter_context"]
    other = client.post("/api/locations/logs/log", json={"filename": "other.log"}).json["filter_context"]
    exact = client.post("/api/saved-filters", json=definition("Exact", "file", source=source)).json
    family = client.post("/api/saved-filters", json=definition("Family", "family", source=source)).json
    assert exact["target"] == roll["file"] != main["file"]
    assert family["target"] == roll["family"] == main["family"] != other["family"]
    # Renaming/editing a scoped filter does not retarget it to the current file.
    updated = client.put(f"/api/saved-filters/{exact['id']}", json=definition("Renamed", "file"))
    assert updated.json["target"] == exact["target"]
    upload = client.post("/api/log", data={"file": (BytesIO(b"error"), "app.log")})
    uploaded = client.post("/api/saved-filters", json=definition(
        "Upload", "file", source={"kind": "upload", "filename": "app.log"},
    )).json
    assert uploaded["target"] == upload.json["filter_context"]["file"] != main["file"]
    assert upload.json["filter_context"]["family"] is None
    assert client.post("/api/saved-filters", json=definition(
        "Invalid", "family", source={"kind": "upload", "filename": "app.log"},
    )).status_code == 400


def test_scope_changes_require_source_and_copy_keeps_original(filters_app):
    app, _ = filters_app
    client = app.test_client()
    saved = client.post("/api/saved-filters", json=definition()).json
    endpoint = f"/api/saved-filters/{saved['id']}"
    assert client.put(endpoint, json=definition(scope="file")).status_code == 400
    exact = client.put(endpoint, json=definition(
        scope="file", source={"locationId": "logs", "filename": "app.log"},
    )).json
    assert exact["scope"] == "file"
    copy = client.post("/api/saved-filters", json=definition("Copy")).json
    assert copy["id"] != saved["id"]
    assert len(client.get("/api/saved-filters").json["filters"]) == 2
    global_filter = client.put(endpoint, json=definition()).json
    assert global_filter["target"] is None


@pytest.mark.parametrize("change", [
    {"name": ""}, {"name": " "}, {"name": "x" * 101}, {"scope": []},
    {"scope": "unknown"}, {"expression": None}, {"extra": True},
    {"expression": {"operator": "AND", "children": []}},
    {"expression": {"operator": "OR", "children": "invalid"}},
    {"scope": "file", "source": {"locationId": "logs", "filename": "../app.log"}},
    {"scope": "file", "source": {"locationId": "missing", "filename": "app.log"}},
    {"scope": "file", "source": {"locationId": "logs", "filename": "private.txt"}},
])
def test_invalid_definitions_are_rejected_without_saving(filters_app, change):
    client = filters_app[0].test_client()
    response = client.post("/api/saved-filters", json={**definition(), **change})
    assert response.status_code == 400
    assert response.json["error"]
    assert client.get("/api/saved-filters").json["filters"] == []


def test_invalid_nodes_and_duplicate_names_do_not_overwrite(filters_app):
    client = filters_app[0].test_client()
    saved = client.post("/api/saved-filters", json=definition()).json
    assert client.post("/api/saved-filters", json=definition("errors")).status_code == 400
    for field, value in (("id", ""), ("field", []), ("operator", []), ("enabled", "yes"),
                         ("value", 1), ("children", None), ("end", 123)):
        payload = definition("Bad")
        payload["expression"]["children"][0][field] = value
        assert client.post("/api/saved-filters", json=payload).status_code == 400
    duplicate = definition("Duplicate")
    duplicate["expression"]["children"].append(deepcopy(TREE["children"][0]))
    assert client.post("/api/saved-filters", json=duplicate).status_code == 400
    assert client.get("/api/saved-filters").json["filters"] == [saved]


def test_custom_fields_and_case_insensitive_matching_are_persisted(filters_app):
    payload = definition("Custom")
    node = payload["expression"]["children"][0]
    node.update({
        "field": "request_id",
        "operator": "regex",
        "value": "^abc",
        "case_sensitive": False,
    })
    response = filters_app[0].test_client().post("/api/saved-filters", json=payload)
    assert response.status_code == 201
    assert response.json["expression"]["children"][0]["case_sensitive"] is False


def test_database_errors_are_explicit(filters_app):
    app, _ = filters_app
    store = app.extensions["settings_store"]
    with sqlite3.connect(store.path) as connection:
        connection.execute("DROP TABLE saved_filters")
    client = app.test_client()
    for response in (
        client.get("/api/saved-filters"),
        client.post("/api/saved-filters", json=definition()),
        client.delete("/api/saved-filters/missing"),
    ):
        assert response.status_code == 503
        assert response.json["error"]


def test_tree_storage_limits_and_empty_tree(filters_app):
    client = filters_app[0].test_client()
    empty = {**definition(), "expression": {"operator": "OR", "children": []}}
    assert client.post("/api/saved-filters", json=empty).status_code == 201
    node = {**TREE["children"][0], "children": []}
    for count, expected in ((1000, 201), (1001, 400)):
        payload = definition(f"Count {count}")
        payload["expression"]["children"] = [{**node, "id": str(index)} for index in range(count)]
        assert client.post("/api/saved-filters", json=payload).status_code == expected
    for depth, expected in ((32, 201), (33, 400)):
        payload = definition(f"Depth {depth}")
        nodes = payload["expression"]["children"] = []
        for index in range(depth):
            child = {**node, "id": str(index), "children": []}
            nodes.append(child)
            nodes = child["children"]
        assert client.post("/api/saved-filters", json=payload).status_code == expected
    payload = definition("Too large")
    payload["expression"]["children"] = [
        {**node, "id": str(index), "value": "x" * 10000} for index in range(20)
    ]
    assert client.post("/api/saved-filters", json=payload).status_code == 400
