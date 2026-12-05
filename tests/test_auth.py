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
    public = {
        "static", "api.index", "api.auth_session", "api.login",
        "api.auth_providers", "api.oauth_login", "api.oauth_callback",
    }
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


def test_auth_providers_discovery_endpoint(app):
    client = app.test_client()
    response = client.get("/api/auth/providers")
    assert response.status_code == 200
    assert response.json == {"anonymous": False, "password_auth": True, "sso_providers": []}


def test_config_auth_provider_validation(tmp_path):
    from log_view_web.config import load_configuration

    # Valid config with LDAP and OIDC
    valid_cfg = tmp_path / "valid_auth.yaml"
    valid_cfg.write_text("""
locations: []
auth:
  cookie_secure: true
  providers:
    - type: local
      id: local
      name: Local
    - type: ldap
      id: ad
      name: Active Directory
      server_url: 'ldaps://ldap.example.com'
      bind_dn_template: '{username}@example.com'
    - type: oidc
      id: entraid
      name: Entra ID
      client_id: 'app-client-id'
      client_secret: 'app-secret'
      tenant_id: 'common'
""", encoding="utf-8")
    conf = load_configuration(valid_cfg)
    assert len(conf.auth.providers) == 3
    assert conf.auth.cookie_secure is True

    # Duplicate provider ID
    dup_cfg = tmp_path / "dup.yaml"
    dup_cfg.write_text("""
locations: []
auth:
  providers:
    - type: local
      id: same-id
    - type: local
      id: same-id
""", encoding="utf-8")
    with pytest.raises(ConfigurationError, match="id must be unique"):
        load_configuration(dup_cfg)

    # Missing LDAP search or bind template
    bad_ldap = tmp_path / "bad_ldap.yaml"
    bad_ldap.write_text("""
locations: []
auth:
  providers:
    - type: ldap
      server_url: 'ldap://localhost'
""", encoding="utf-8")
    with pytest.raises(ConfigurationError, match="bind_dn_template or search_base"):
        load_configuration(bad_ldap)

    # Missing OIDC client_secret
    bad_oidc = tmp_path / "bad_oidc.yaml"
    bad_oidc.write_text("""
locations: []
auth:
  providers:
    - type: oidc
      client_id: 'client-id-only'
      tenant_id: 'common'
""", encoding="utf-8")
    with pytest.raises(ConfigurationError, match="client_id and client_secret"):
        load_configuration(bad_oidc)


def test_ldap_provider_direct_bind(tmp_path, monkeypatch):
    import ldap3
    from ldap3.core.exceptions import LDAPCommunicationError

    cfg = tmp_path / "ldap.yaml"
    cfg.write_text("""
locations: []
auth:
  providers:
    - type: ldap
      id: test-ldap
      server_url: 'ldap://ldap.test'
      bind_dn_template: 'uid={username},ou=people,dc=test'
""", encoding="utf-8")
    ldap_app = create_app(cfg)
    ldap_app.config.update(TESTING=True)
    client = ldap_app.test_client()

    # Discover providers
    providers_resp = client.get("/api/auth/providers")
    assert providers_resp.status_code == 200
    assert providers_resp.json["password_auth"] is True

    # Mock LDAP Connection
    bind_calls = []

    class MockConnection:
        def __init__(self, server, user=None, password=None, auto_bind=False, receive_timeout=5):
            self.user = user
            self.password = password

        def bind(self):
            bind_calls.append((self.user, self.password))
            return self.user == "uid=alice,ou=people,dc=test" and self.password == "secret123"

        def unbind(self):
            pass

    monkeypatch.setattr(ldap3, "Connection", MockConnection)

    # Successful login
    csrf = client.get("/api/auth/session").json["csrf_token"]
    resp = client.post("/api/auth/login", json={"username": "alice", "password": "secret123"},
                       headers={"X-CSRF-Token": csrf})
    assert resp.status_code == 200
    assert resp.json["username"] == "alice"
    assert client.get("/api/locations").status_code == 200

    # Invalid credentials
    csrf = client.get("/api/auth/session").json["csrf_token"]
    resp_fail = client.post("/api/auth/login", json={"username": "alice", "password": "wrongpassword"},
                            headers={"X-CSRF-Token": csrf})
    assert resp_fail.status_code == 401

    # LDAP server communication error -> 503
    def failing_bind(self):
        raise LDAPCommunicationError("Network unreachable")

    monkeypatch.setattr(MockConnection, "bind", failing_bind)
    resp_err = client.post("/api/auth/login", json={"username": "alice", "password": "secret123"},
                           headers={"X-CSRF-Token": csrf})
    assert resp_err.status_code == 503


def test_ldap_provider_search_then_bind(tmp_path, monkeypatch):
    import ldap3

    cfg = tmp_path / "ldap_search.yaml"
    cfg.write_text("""
locations: []
auth:
  providers:
    - type: ldap
      id: test-ldap-search
      server_url: 'ldap://ldap.test'
      search_base: 'ou=users,dc=test'
      search_filter: '(sAMAccountName={username})'
      bind_user_dn: 'cn=admin,dc=test'
      bind_password: 'admin-password'
""", encoding="utf-8")
    ldap_app = create_app(cfg)
    ldap_app.config.update(TESTING=True)
    client = ldap_app.test_client()

    class MockEntry:
        def __init__(self, dn):
            self.entry_dn = dn

    class MockConnection:
        def __init__(self, server, user=None, password=None, auto_bind=False, receive_timeout=5):
            self.user = user
            self.password = password
            self.entries = []

        def bind(self):
            if self.user == "cn=admin,dc=test":
                return self.password == "admin-password"
            return self.user == "cn=bob,ou=users,dc=test" and self.password == "bobpass"

        def search(self, search_base, search_filter, attributes=None):
            if search_filter == "(sAMAccountName=bob)":
                self.entries = [MockEntry("cn=bob,ou=users,dc=test")]
            else:
                self.entries = []

        def unbind(self):
            pass

    monkeypatch.setattr(ldap3, "Connection", MockConnection)

    csrf = client.get("/api/auth/session").json["csrf_token"]
    # Success
    resp = client.post("/api/auth/login", json={"username": "bob", "password": "bobpass"},
                       headers={"X-CSRF-Token": csrf})
    assert resp.status_code == 200
    assert resp.json["username"] == "bob"

    # User not found (new client without session)
    client2 = ldap_app.test_client()
    csrf2 = client2.get("/api/auth/session").json["csrf_token"]
    resp_nf = client2.post("/api/auth/login", json={"username": "unknown", "password": "any"},
                           headers={"X-CSRF-Token": csrf2})
    assert resp_nf.status_code == 401


def test_oidc_provider_flow_and_live_socket(tmp_path, monkeypatch):
    import json
    import urllib.request
    from urllib.error import HTTPError

    cfg = tmp_path / "oidc.yaml"
    cfg.write_text("""
locations: []
auth:
  providers:
    - type: oidc
      id: entraid
      name: Microsoft Entra ID
      client_id: 'test-client-id'
      client_secret: 'test-client-secret'
      tenant_id: 'test-tenant'
""", encoding="utf-8")
    oidc_app = create_app(cfg)
    oidc_app.config.update(TESTING=True, TAIL_INTERVAL=0.01)
    client = oidc_app.test_client()

    # Providers discovery includes SSO provider
    providers_resp = client.get("/api/auth/providers")
    assert providers_resp.status_code == 200
    assert len(providers_resp.json["sso_providers"]) == 1
    sso = providers_resp.json["sso_providers"][0]
    assert sso["id"] == "entraid"
    assert sso["name"] == "Microsoft Entra ID"
    assert sso["auth_url"] == "/api/auth/oauth/login?provider=entraid"

    # Step 1: Initiate OAuth Login -> Redirects to Microsoft
    login_resp = client.get("/api/auth/oauth/login?provider=entraid")
    assert login_resp.status_code == 302
    location = login_resp.headers["Location"]
    assert "https://login.microsoftonline.com/test-tenant/oauth2/v2.0/authorize" in location
    assert "client_id=test-client-id" in location
    assert "state=" in location

    # Extract state from redirect URL
    import urllib.parse
    parsed = urllib.parse.urlparse(location)
    params = urllib.parse.parse_qs(parsed.query)
    state = params["state"][0]
    nonce = params["nonce"][0]

    # Callback with invalid state -> 400
    bad_cb = client.get("/api/auth/oauth/callback?code=mock-code&state=invalid-state")
    assert bad_cb.status_code == 400

    # Mock token exchange response from Microsoft
    # Payload id_token with preferred_username
    import base64
    header_b64 = base64.urlsafe_b64encode(b'{"alg":"none"}').decode().rstrip("=")
    claims_json = json.dumps({
        "preferred_username": "azure.user@example.com",
        "name": "Azure User",
        "email": "azure.user@example.com",
        "nonce": nonce,
    }).encode("utf-8")
    claims_b64 = base64.urlsafe_b64encode(claims_json).decode().rstrip("=")
    fake_id_token = f"{header_b64}.{claims_b64}."

    class MockHTTPResponse:
        def __init__(self, data):
            self._data = data
        def read(self):
            return self._data
        def decode(self, *args, **kwargs):
            return self._data.decode(*args, **kwargs)
        def __enter__(self):
            return self
        def __exit__(self, exc_type, exc_val, exc_tb):
            pass

    def mock_urlopen(req, timeout=10):
        token_resp = json.dumps({
            "access_token": "mock-access-token",
            "id_token": fake_id_token,
            "token_type": "Bearer",
        }).encode("utf-8")
        return MockHTTPResponse(token_resp)

    monkeypatch.setattr(urllib.request, "urlopen", mock_urlopen)

    # Step 2: Callback with valid state and code -> 302 redirect to / and session cookie minted
    cb_resp = client.get(f"/api/auth/oauth/callback?code=mock-auth-code&state={state}")
    assert cb_resp.status_code == 302
    assert cb_resp.headers["Location"] == "/"
    cookie = client.get_cookie(COOKIE_NAME)
    assert cookie is not None

    # Step 3: Verify authenticated session
    session_resp = client.get("/api/auth/session")
    assert session_resp.status_code == 200
    assert session_resp.json["username"] == "azure.user@example.com"
    csrf_token = session_resp.json["csrf_token"]

    # Step 4: Verify WebSocket connection works with OIDC session
    socketio = oidc_app.extensions["socketio"]
    socket = socketio.test_client(oidc_app, flask_test_client=client, auth={"csrf_token": csrf_token})
    assert socket.is_connected()
    socket.disconnect()

    # Step 5: Test logout
    assert client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf_token}).status_code == 200
    assert client.get("/api/locations").status_code == 401


def test_anonymous_auth_mode_auto_mints_session_and_allows_access(tmp_path):
    cfg = tmp_path / "anonymous.yaml"
    cfg.write_text("""
locations: []
auth:
  anonymous: true
""", encoding="utf-8")
    # Startup succeeds without any users.yaml file
    anon_app = create_app(cfg)
    anon_app.config.update(TESTING=True, TAIL_INTERVAL=0.01)
    client = anon_app.test_client()

    # Providers discovery indicates anonymous mode is enabled
    providers_resp = client.get("/api/auth/providers")
    assert providers_resp.status_code == 200
    assert providers_resp.json["anonymous"] is True

    # /api/auth/session mints an anonymous session
    session_resp = client.get("/api/auth/session")
    assert session_resp.status_code == 200
    assert session_resp.json["username"] == "anonymous"
    assert session_resp.json["anonymous"] is True
    csrf_token = session_resp.json["csrf_token"]
    assert csrf_token

    # Data endpoints succeed with session
    assert client.get("/api/locations").status_code == 200
    assert client.get("/api/saved-filters").status_code == 200

    # Fresh client accessing endpoints directly without session gets auto-minted anonymous session
    fresh_client = anon_app.test_client()
    locations_resp = fresh_client.get("/api/locations")
    assert locations_resp.status_code == 200
    assert fresh_client.get_cookie(COOKIE_NAME) is not None

    # Mutation with valid CSRF succeeds
    post_filter = client.post("/api/saved-filters", json={
        "name": "Test Filter",
        "scope": "all",
        "expression": {
            "operator": "OR",
            "children": [
                {"id": "first", "enabled": True, "field": "message", "operator": "contains", "value": "test", "children": []}
            ],
        },
    }, headers={"X-CSRF-Token": csrf_token})
    assert post_filter.status_code == 201

    # Mutation without CSRF is rejected with 403
    bad_mutation = fresh_client.post("/api/saved-filters", json={
        "name": "Bad Filter",
        "scope": "all",
        "expression": {
            "operator": "OR",
            "children": [
                {"id": "first", "enabled": True, "field": "message", "operator": "contains", "value": "test", "children": []}
            ],
        },
    })
    assert bad_mutation.status_code == 403

    # WebSocket connection connects using the anonymous session and CSRF token
    socketio = anon_app.extensions["socketio"]
    socket = socketio.test_client(anon_app, flask_test_client=client, auth={"csrf_token": csrf_token})
    assert socket.is_connected()
    socket.disconnect()


def test_anonymous_auth_disabled_alias_and_invalid_settings(tmp_path):
    # Test auth.disabled: true alias
    cfg_disabled = tmp_path / "disabled.yaml"
    cfg_disabled.write_text("""
locations: []
auth:
  disabled: true
""", encoding="utf-8")
    app_disabled = create_app(cfg_disabled)
    assert app_disabled.extensions["auth_store"].is_anonymous is True

    # Test invalid values fail closed during config parsing
    bad_anon = tmp_path / "bad_anon.yaml"
    bad_anon.write_text("""
locations: []
auth:
  anonymous: 'not-a-bool'
""", encoding="utf-8")
    with pytest.raises(ConfigurationError, match="auth.anonymous must be a boolean"):
        create_app(bad_anon)

    bad_dis = tmp_path / "bad_dis.yaml"
    bad_dis.write_text("""
locations: []
auth:
  disabled: 123
""", encoding="utf-8")
    with pytest.raises(ConfigurationError, match="auth.disabled must be a boolean"):
        create_app(bad_dis)
