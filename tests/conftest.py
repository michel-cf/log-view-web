import pytest
from flask import Flask
from flask.testing import FlaskClient
from flask_socketio import SocketIO
import yaml

from log_view_web.passwords import hash_password


@pytest.fixture(autouse=True)
def isolated_settings_database(tmp_path, monkeypatch):
    monkeypatch.setenv("LOG_VIEW_WEB_DATABASE", str(tmp_path / "settings.sqlite3"))
    monkeypatch.setenv("LOG_VIEW_WEB_AUTH_DATABASE", str(tmp_path / "auth.sqlite3"))


@pytest.fixture(scope="session")
def test_password_hash():
    return hash_password("test-password", iterations=1000)


@pytest.fixture(autouse=True)
def authentication(tmp_path_factory, monkeypatch, request, test_password_hash):
    users = tmp_path_factory.mktemp("accounts") / "users.yaml"
    users.write_text(yaml.safe_dump({"users": {"tester": test_password_hash}}), encoding="utf-8")
    monkeypatch.setenv("LOG_VIEW_WEB_USERS", str(users))
    monkeypatch.setenv("LOG_VIEW_WEB_COOKIE_SECURE", "false")
    if request.node.get_closest_marker("unauthenticated"):
        return

    class AuthenticatedClient(FlaskClient):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.csrf = self.get("/api/auth/session").json["csrf_token"]
            response = self.post("/api/auth/login", json={"username": "tester", "password": "test-password"})
            assert response.status_code == 200
            self.csrf = response.json["csrf_token"]

        def open(self, *args, **kwargs):
            headers = dict(kwargs.pop("headers", {}) or {})
            if hasattr(self, "csrf"):
                headers.setdefault("X-CSRF-Token", self.csrf)
            return super().open(*args, headers=headers, **kwargs)

    monkeypatch.setattr(Flask, "test_client_class", AuthenticatedClient)
    socket_test_client = SocketIO.test_client

    def authenticated_socket(socketio, app, **kwargs):
        client = app.test_client()
        return socket_test_client(
            socketio, app, flask_test_client=client, auth={"csrf_token": client.csrf}, **kwargs,
        )

    monkeypatch.setattr(SocketIO, "test_client", authenticated_socket)
