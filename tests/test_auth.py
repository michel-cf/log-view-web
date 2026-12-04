import base64
import hashlib
import os
from pathlib import Path
import sqlite3
import time

from click.testing import CliRunner
import pytest

from log_view_web import create_app
from log_view_web.auth import COOKIE_NAME, load_users
from log_view_web.config import ConfigurationError
from log_view_web.passwords import ITERATIONS, hash_password, main, verify_password


pytestmark = pytest.mark.unauthenticated


@pytest.fixture()
def app(tmp_path):
    config = tmp_path / "locations.yaml"
    config.write_text("locations: []", encoding="utf-8")
    app = create_app(config)
    app.config.update(TESTING=True, TAIL_INTERVAL=0.01)
    return app


def sign_in(client, username="tester", password="test-password"):
    csrf = client.get("/api/auth/session").json["csrf_token"]
    return client.post("/api/auth/login", json={"username": username, "password": password},
                       headers={"X-CSRF-Token": csrf})


def test_hash_is_salted_and_django_compatible():
    encoded = hash_password("a long password")
    algorithm, rounds, salt, digest = encoded.split("$")
    assert algorithm == "pbkdf2_sha256"
    assert int(rounds) == ITERATIONS
    assert len(salt) == 22
    assert digest == base64.b64encode(hashlib.pbkdf2_hmac(
        "sha256", b"a long password", salt.encode(), int(rounds),
    )).decode()
    assert verify_password("a long password", encoded)
    assert not verify_password("incorrect", encoded)
    assert encoded != hash_password("a long password")
    legacy = "pbkdf2_sha256$390000$DjangoSalt$" + base64.b64encode(
        hashlib.pbkdf2_hmac("sha256", b"password", b"DjangoSalt", 390000),
    ).decode()
    assert verify_password("password", legacy)


def test_password_cli_prompts_without_echo_and_supports_arguments():
    runner = CliRunner()
    interactive = runner.invoke(main, input="hidden-password\nhidden-password\n")
    assert interactive.exit_code == 0
    assert "hidden-password" not in interactive.output
    assert verify_password("hidden-password", interactive.output.splitlines()[-1])
    driven = runner.invoke(main, ["--password", "argument-password", "--iterations", "600001"])
    assert driven.exit_code == 0
    assert driven.output.startswith("pbkdf2_sha256$600001$")
    assert verify_password("argument-password", driven.output.strip())
    assert runner.invoke(main, ["--password", ""]).exit_code != 0
    assert runner.invoke(main, ["--iterations", "1"]).exit_code != 0
    assert runner.invoke(main, input="first\nsecond\n").exit_code != 0


@pytest.mark.parametrize("content", [
    "", "users: []", "users:\n  alice: plaintext",
    "users:\n  alice: 123", "users:\n  '': password", "users:\n  123: password",
    "users:\n  alice: first\n  alice: second", "users: {}\nextra: true",
    "users:\n  alice: pbkdf2_sha256$0$salt$hash",
    "users:\n  alice: pbkdf2_sha256$9999999999$salt$hash",
    "users:\n  alice: pbkdf2_sha256$600000$salt$hash",
])
def test_bad_users_file_fails_closed(tmp_path, content):
    path = tmp_path / "bad-users.yaml"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ConfigurationError):
        load_users(path)


def test_missing_users_file_prevents_startup(tmp_path):
    with pytest.raises(ConfigurationError, match="users file"):
        create_app(users_path=tmp_path / "missing.yaml")


def test_every_data_endpoint_requires_authentication(app):
    client = app.test_client()
    public = {"static", "api.index", "api.auth_session", "api.login"}
    for rule in app.url_map.iter_rules():
        if rule.endpoint in public:
            continue
        path = str(rule)
        for argument in rule.arguments:
            path = path.replace(f"<{argument}>", "sample")
        for method in rule.methods:
            response = client.open(path, method=method)
            assert response.status_code == 401, (path, method, response.status_code)
            assert response.headers["Cache-Control"] == "no-store"
    assert client.get("/api/future-endpoint").status_code == 401
    assert client.get("/api/auth/session").json["username"] is None


def test_login_csrf_rotation_cookie_flags_and_logout_replay(app):
    client = app.test_client()
    initial = client.get("/api/auth/session")
    initial_token = client.get_cookie(COOKIE_NAME).value
    credentials = {"username": "tester", "password": "test-password"}
    assert client.post("/api/auth/login", json=credentials).status_code == 403
    assert client.post("/api/auth/login", json=credentials, headers={"X-CSRF-Token": "\u00e9"}).status_code == 403
    response = sign_in(client)
    assert response.status_code == 200
    assert response.json["username"] == "tester"
    assert response.json["csrf_token"] != initial.json["csrf_token"]
    cookie = response.headers["Set-Cookie"]
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie and "Path=/" in cookie
    token = client.get_cookie(COOKIE_NAME).value
    assert token != initial_token
    assert app.extensions["auth_store"].get(initial_token) is None
    assert client.get("/api/locations").status_code == 200
    assert client.post("/api/log").status_code == 403
    assert client.post("/api/log", headers={"X-CSRF-Token": response.json["csrf_token"]}).status_code == 400
    assert client.get("/api/auth/logout").status_code == 405
    assert client.post("/api/auth/logout").status_code == 403
    assert client.post("/api/auth/logout", headers={"X-CSRF-Token": response.json["csrf_token"]}).status_code == 200
    client.set_cookie(COOKIE_NAME, token)
    assert client.get("/api/locations").status_code == 401


def test_login_errors_are_generic_and_throttled(app):
    client = app.test_client()
    bad_password = sign_in(client, password="wrong")
    unknown_user = sign_in(client, username="nobody")
    assert bad_password.status_code == unknown_user.status_code == 401
    assert bad_password.json == unknown_user.json == {"error": "Invalid username or password."}
    for _ in range(8):
        assert sign_in(client, password="wrong").status_code == 401
    response = sign_in(client)
    assert response.status_code == 429 and response.headers["Retry-After"] == "60"


def test_expired_forged_and_changed_credentials_are_rejected(app):
    client = app.test_client()
    sign_in(client)
    token = client.get_cookie(COOKIE_NAME).value
    store = app.extensions["auth_store"]
    with sqlite3.connect(store.path) as connection:
        connection.execute("UPDATE auth_sessions SET expires = ?", (time.time() - 1,))
    assert client.get("/api/locations").status_code == 401
    assert store.get(token) is None
    client.set_cookie(COOKIE_NAME, "forged-token")
    assert client.get("/api/locations").status_code == 401
    sign_in(client)
    users = Path(os.environ["LOG_VIEW_WEB_USERS"])
    users.write_text(f"users:\n  tester: {hash_password('changed', iterations=1000)}", encoding="utf-8")
    assert client.get("/api/locations").status_code == 401
    assert sign_in(client).status_code == 401
    assert sign_in(client, password="changed").status_code == 200


def test_users_add_remove_and_invalid_yaml_take_effect_without_restart(app, test_password_hash):
    client = app.test_client()
    sign_in(client)
    users = Path(os.environ["LOG_VIEW_WEB_USERS"])
    users.write_text(f"users:\n  new-user: {test_password_hash}\n", encoding="utf-8")
    assert client.get("/api/locations").status_code == 401
    assert sign_in(client).status_code == 401
    assert sign_in(client, username="new-user").status_code == 200
    users.write_text("users: [invalid", encoding="utf-8")
    assert client.get("/api/locations").status_code == 503
    assert sign_in(app.test_client()).status_code == 503
    users.unlink()
    assert client.get("/api/locations").status_code == 503
    users.write_text(f"users:\n  new-user: {test_password_hash}\n", encoding="utf-8")
    assert client.get("/api/locations").status_code == 200


def test_empty_users_mapping_disables_all_accounts(app):
    client = app.test_client()
    sign_in(client)
    Path(os.environ["LOG_VIEW_WEB_USERS"]).write_text("users: {}\n", encoding="utf-8")
    assert client.get("/api/locations").status_code == 401
    assert sign_in(client).status_code == 401


def test_editing_another_account_keeps_unchanged_sessions(app, test_password_hash):
    client = app.test_client()
    sign_in(client)
    token = client.get_cookie(COOKIE_NAME).value
    users = Path(os.environ["LOG_VIEW_WEB_USERS"])
    replacement = users.with_suffix(".new")
    replacement.write_text(
        f"users:\n  tester: {test_password_hash}\n  another: {test_password_hash}\n", encoding="utf-8",
    )
    replacement.replace(users)
    assert client.get("/api/locations").status_code == 200
    assert client.get_cookie(COOKIE_NAME).value == token
    assert sign_in(app.test_client(), username="another").status_code == 200


def test_sessions_survive_restart_and_logout_is_shared(app, tmp_path):
    first = app.test_client()
    csrf = sign_in(first).json["csrf_token"]
    token = first.get_cookie(COOKIE_NAME).value
    restarted = create_app(tmp_path / "locations.yaml")
    second = restarted.test_client()
    second.set_cookie(COOKIE_NAME, token)
    assert second.get("/api/locations").status_code == 200
    assert second.post("/api/auth/logout", headers={"X-CSRF-Token": csrf}).status_code == 200
    assert first.get("/api/locations").status_code == 401


def test_storage_failure_returns_error_not_access(app):
    client = app.test_client()
    sign_in(client)
    store = app.extensions["auth_store"]
    store.path.unlink()
    store.path.mkdir()
    assert client.get("/api/locations").status_code == 503
    assert client.get("/api/auth/session").status_code == 503


def test_secure_cookie_option(app):
    app.config["AUTH_COOKIE_SECURE"] = True
    assert "Secure" in app.test_client().get("/api/auth/session").headers["Set-Cookie"]


def test_socket_requires_login_and_csrf_and_rechecks_session(app):
    socketio = app.extensions["socketio"]
    assert not socketio.test_client(app).is_connected()
    client = app.test_client()
    csrf = sign_in(client).json["csrf_token"]
    assert not socketio.test_client(app, flask_test_client=client).is_connected()
    assert not socketio.test_client(app, flask_test_client=client, auth={"csrf_token": "wrong"}).is_connected()
    socket = socketio.test_client(app, flask_test_client=client, auth={"csrf_token": csrf})
    assert socket.is_connected()
    client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf})
    socket.emit("tail_subscribe", {})
    assert not socket.is_connected()
    assert not socketio.test_client(app, flask_test_client=client, auth={"csrf_token": csrf}).is_connected()


@pytest.mark.parametrize("revocation", ["logout", "password", "removal", "invalid", "expired"])
def test_active_tail_stops_after_revocation(tmp_path, revocation, test_password_hash):
    log = tmp_path / "app.log"
    log.write_text("private data\n", encoding="utf-8")
    config = tmp_path / "locations.yaml"
    config.write_text("locations:\n  - id: logs\n    base_path: .\n    selectors: ['app\\.log']\n", encoding="utf-8")
    app = create_app(config)
    app.config["TAIL_INTERVAL"] = 0.01
    client = app.test_client()
    csrf = sign_in(client).json["csrf_token"]
    socket = app.extensions["socketio"].test_client(app, flask_test_client=client, auth={"csrf_token": csrf})
    socket.emit("tail_subscribe", {
        "locationId": "logs", "filename": "app.log", "parser_format": "default",
        "line_buffer_size": 100, "subscription": 1,
    })
    deadline = time.monotonic() + 3
    while not socket.get_received():
        assert time.monotonic() < deadline
        time.sleep(0.01)
    if revocation == "logout":
        client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf})
    elif revocation == "expired":
        with sqlite3.connect(app.extensions["auth_store"].path) as connection:
            connection.execute("UPDATE auth_sessions SET expires = ?", (time.time() - 1,))
    else:
        contents = {
            "password": f"users:\n  tester: {hash_password('changed', iterations=1000)}\n",
            "removal": f"users:\n  other: {test_password_hash}\n",
            "invalid": "users: [invalid",
        }
        Path(os.environ["LOG_VIEW_WEB_USERS"]).write_text(contents[revocation], encoding="utf-8")
    while socket.is_connected() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert not socket.is_connected()
