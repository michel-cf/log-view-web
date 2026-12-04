import time

import pytest
import socketio
import yaml

from log_view_web import create_app
from log_view_web.log_reader import LINE_BUFFER_SIZE, TailReader


def append(path, content):
    with path.open("ab") as stream:
        stream.write(content)


def test_tail_partial_utf8_newlines_and_no_duplicate_lines(tmp_path):
    path = tmp_path / "app.log"
    path.write_bytes(b"\xef\xbb\xbfhello\r\npart")
    reader = TailReader()
    initial = reader.read(path)
    assert initial.reset
    assert [line.text for line in initial.lines] == ["hello", "part"]
    assert reader.read(path) is None
    append(path, b"ial \xe2")
    update = reader.read(path)
    assert update.replace_from == 2
    assert [(line.number, line.text) for line in update.lines] == [(2, "partial ")]
    append(path, b"\x82")
    assert reader.read(path) is None
    append(path, b"\xac\r")
    assert reader.read(path).lines[0].text == "partial \u20ac"
    append(path, b"\nthird\n")
    update = reader.read(path)
    assert update.replace_from == 3
    assert [(line.number, line.text) for line in update.lines] == [(3, "third")]
    assert update.total_lines == 3
    assert reader.read(path) is None


@pytest.mark.parametrize("content,expected", [
    (b"\r", [""]), (b"\n\r", ["", ""]), (b"a\r\nb\rc\n", ["a", "b", "c"]),
    (b"\r\n\r\n", ["", ""]),
])
def test_tail_universal_newlines_including_empty_final_cr(tmp_path, content, expected):
    path = tmp_path / "app.log"
    path.write_bytes(content)
    reader = TailReader()
    update = reader.read(path)
    assert [line.text for line in update.lines] == expected
    assert update.total_lines == len(expected)
    if content.endswith(b"\r"):
        append(path, b"\n")
        assert reader.read(path) is None


def test_tail_retains_latest_buffer_and_limits_large_updates(tmp_path):
    path = tmp_path / "large.log"
    path.write_bytes(b"line\n" * (LINE_BUFFER_SIZE + 5))
    reader = TailReader()
    initial = reader.read(path)
    assert len(initial.lines) == LINE_BUFFER_SIZE
    assert initial.lines[0].number == 6
    assert initial.truncated
    append(path, b"next\n" * (LINE_BUFFER_SIZE + 10))
    update = reader.read(path)
    assert len(update.lines) == LINE_BUFFER_SIZE
    assert update.lines[-1].number == 2 * LINE_BUFFER_SIZE + 15
    assert not update.reset
    assert update.replace_from == LINE_BUFFER_SIZE + 6


def test_tail_uses_configured_buffer_size(tmp_path):
    path = tmp_path / "small.log"
    path.write_bytes(b"one\ntwo\nthree\nfour\n")
    update = TailReader(line_limit=2).read(path)
    assert [line.number for line in update.lines] == [3, 4]
    assert update.truncated


def test_tail_rotation_truncation_and_rewrite(tmp_path):
    path = tmp_path / "app.log"
    path.write_bytes(b"old\n")
    reader = TailReader()
    reader.read(path)
    path.rename(tmp_path / "app.log.1")
    path.write_bytes(b"new\n")
    assert reader.read(path).reset
    path.write_bytes(b"")
    update = reader.read(path)
    assert update.reset and update.total_lines == 0 and update.lines == ()
    append(path, b"first\n")
    assert reader.read(path).lines[0].number == 1
    path.write_bytes(b"rewritten and longer\n")
    update = reader.read(path)
    assert update.reset and update.lines[0].text == "rewritten and longer"


def test_tail_uses_selected_parser_and_reports_invalid_utf8(tmp_path):
    path = tmp_path / "app.log"
    path.write_bytes(b"2026-12-01T04:55:01,238 [worker] WARN example.Service - Slow\n")
    reader = TailReader("without_database")
    assert reader.read(path).lines[0].parsed.level == "WARN"
    append(path, b"\xff")
    with pytest.raises(UnicodeDecodeError):
        reader.read(path)


@pytest.fixture()
def live_app(tmp_path):
    path = tmp_path / "app.log"
    path.write_bytes(b"initial\n")
    (tmp_path / "app.log.1").write_bytes(b"rolled\n")
    config = tmp_path / "locations.yaml"
    config.write_text(yaml.safe_dump({"locations": [{
        "id": "logs", "base_path": str(tmp_path), "selectors": [r".*\.log", r".*\.gz"],
        "rolled_files": [{"pattern": r"(?P<base>.+\.log)\.\d+", "log_file": r"\g<base>"}],
    }]}), encoding="utf-8")
    app = create_app(config)
    app.config.update(TESTING=True, TAIL_INTERVAL=0.01)
    return app, path


def receive(client, name):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        for event in client.get_received():
            if event["name"] == name:
                return event["args"][0]
        time.sleep(0.01)
    pytest.fail(f"No {name} event received")


def subscribe(client, filename="app.log", subscription=1, **extra):
    client.emit("tail_subscribe", {
        "locationId": "logs", "filename": filename, "parser_format": "default",
        "line_buffer_size": 10000, "subscription": subscription, **extra,
    })


def test_socket_snapshot_append_rotation_and_disconnect(live_app):
    app, path = live_app
    socket = app.extensions["socketio"].test_client(app)
    try:
        subscribe(socket)
        initial = receive(socket, "tail_update")
        assert initial["reset"] and initial["subscription"] == 1
        append(path, b"second\n")
        update = receive(socket, "tail_update")
        assert update["lines"][0]["text"] == "second"
        assert update["replace_from"] == 2 and not update["reset"]
        path.rename(path.with_name("app.log.2"))
        assert "reappear" in receive(socket, "tail_error")["error"]
        path.write_bytes(b"new generation\n")
        update = receive(socket, "tail_update")
        assert update["reset"] and update["total_lines"] == 1
        assert update["lines"][0]["text"] == "new generation"
        socket.emit("tail_stop")
        socket.get_received()
        append(path, b"not delivered\n")
        time.sleep(0.05)
        assert not socket.get_received()
    finally:
        socket.disconnect()


def test_socket_uses_configured_buffer_size(live_app):
    app, path = live_app
    path.write_bytes(b"one\ntwo\nthree\n")
    socket = app.extensions["socketio"].test_client(app)
    try:
        subscribe(socket, line_buffer_size=2)
        initial = receive(socket, "tail_update")
        assert [line["number"] for line in initial["lines"]] == [2, 3]
        assert initial["truncated"]
    finally:
        socket.disconnect()


@pytest.mark.parametrize("filename", ["app.log.1", "../app.log", "app.log.gz", "missing.log"])
def test_socket_rejects_non_main_or_unavailable_files(live_app, filename):
    app, _ = live_app
    socket = app.extensions["socketio"].test_client(app)
    try:
        subscribe(socket, filename)
        assert receive(socket, "tail_error")["error"]
    finally:
        socket.disconnect()


def test_socket_rejects_invalid_payloads(live_app):
    app, _ = live_app
    socket = app.extensions["socketio"].test_client(app)
    try:
        for payload in (None, [], {}, {"filename": "../secret.log"}):
            socket.emit("tail_subscribe", payload)
            assert receive(socket, "tail_error")["error"]
        subscribe(socket, parser_format=[])
        assert receive(socket, "tail_error")["error"]
    finally:
        socket.disconnect()


def test_socket_waits_for_initial_rotation_gap(live_app):
    app, path = live_app
    path.unlink()
    socket = app.extensions["socketio"].test_client(app)
    try:
        subscribe(socket)
        assert "reappear" in receive(socket, "tail_error")["error"]
        path.write_bytes(b"after initial gap\n")
        update = receive(socket, "tail_update")
        assert update["reset"]
        assert update["lines"][0]["text"] == "after initial gap"
    finally:
        socket.disconnect()


def test_socket_switch_reconnect_and_client_isolation(live_app):
    app, path = live_app
    other = path.with_name("other.log")
    other.write_bytes(b"other\n")
    first = app.extensions["socketio"].test_client(app)
    second = app.extensions["socketio"].test_client(app)
    try:
        subscribe(first)
        subscribe(second, "other.log")
        receive(first, "tail_update")
        receive(second, "tail_update")
        append(path, b"only first\n")
        assert receive(first, "tail_update")["lines"][0]["text"] == "only first"
        assert not second.get_received()
        subscribe(first, "other.log", 2)
        assert receive(first, "tail_update")["subscription"] == 2
        append(path, b"old source\n")
        append(other, b"both\n")
        assert receive(first, "tail_update")["lines"][0]["text"] == "both"
        assert receive(second, "tail_update")["lines"][0]["text"] == "both"
        first.disconnect()
        append(other, b"while disconnected\n")
        first = app.extensions["socketio"].test_client(app)
        subscribe(first, "other.log", 3)
        update = receive(first, "tail_update")
        assert update["reset"] and update["lines"][-1]["text"] == "while disconnected"
    finally:
        first.disconnect()
        second.disconnect()


def test_http_only_marks_main_files_live(live_app):
    app, _ = live_app
    client = app.test_client()
    assert client.post("/api/locations/logs/log", json={"filename": "app.log"}).json["live"]
    assert not client.post("/api/locations/logs/log", json={"filename": "app.log.1"}).json.get("live")


@pytest.mark.parametrize("url,manager_name", [
    ("redis://localhost:6379/0", "RedisManager"),
    ("rediss://localhost:6379/0", "RedisManager"),
    ("amqp://localhost:5672//", "KombuManager"),
    ("kafka://localhost:9092", "KafkaManager"),
    ("memory://", "KombuManager"),
    ("sqs://", "KombuManager"),
])
@pytest.mark.parametrize("channel", [None, "log-view-web-test"])
def test_yaml_configures_socketio_queue_manager(tmp_path, monkeypatch, url, manager_name, channel):
    calls = []
    manager = socketio.Manager()

    def queue_manager(queue_url, **kwargs):
        calls.append((queue_url, kwargs))
        return manager

    monkeypatch.setattr(socketio, manager_name, queue_manager)
    config = tmp_path / "queue.yaml"
    settings = {"message_queue": url}
    if channel is not None:
        settings["channel"] = channel
    config.write_text(yaml.safe_dump({"locations": [], "socketio": settings}), encoding="utf-8")
    monkeypatch.setenv("LOG_VIEW_WEB_CONFIG", str(config))
    app = create_app()
    assert calls == [(url, {"channel": channel or "flask-socketio", "write_only": False})]
    assert app.extensions["socketio"].server.manager is manager
    assert app.extensions["socketio"].server.async_mode == "threading"
    assert app.test_client().get("/api/locations").json == {"locations": []}
    client = app.extensions["socketio"].test_client(app)
    try:
        client.emit("tail_subscribe", {})
        assert receive(client, "tail_error")["error"]
    finally:
        client.disconnect()


def test_queue_initialization_failure_does_not_fall_back(tmp_path, monkeypatch):
    def unavailable(*args, **kwargs):
        raise RuntimeError("Queue client dependency is not installed.")

    monkeypatch.setattr(socketio, "RedisManager", unavailable)
    config = tmp_path / "queue.yaml"
    config.write_text("locations: []\nsocketio:\n  message_queue: 'redis://'\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="dependency is not installed"):
        create_app(config)
