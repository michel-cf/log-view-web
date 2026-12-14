from dataclasses import asdict
from pathlib import Path
import secrets
from threading import Lock
from uuid import uuid4

from flask import Blueprint, current_app, g, jsonify, redirect, request, send_from_directory

from .auth import (
    AuthenticationError,
    AuthProviderManager,
    AuthStore,
    COOKIE_NAME,
    SESSION_SECONDS,
    UserIdentity,
)
from .config import ConfigurationError, LogLocation
from .file_sources import FileUnavailableError, is_live_file, list_files, log_family, resolve_file, valid_filename
from .log_reader import LogView, read_log_file, read_log_path, read_remote_log, validate_line_buffer_size
from .log_parser import parser_definition, parse_log_line_with_diagnostic
from .remote_client import (
    RemoteAuthenticationError,
    RemoteConnectionError,
    RemoteError,
    RemoteNotFoundError,
    RemotePermissionError,
)
from .settings import FileIdentity, FileSettings, SettingsError, SettingsStore
from .saved_filters import validate_tree
from .passwords import MAX_PASSWORD_LENGTH, verify_password


api = Blueprint("api", __name__)
_current_view: LogView | None = None
_view_lock = Lock()


def _auth() -> AuthStore:
    return current_app.extensions["auth_store"]


def _auth_manager() -> AuthProviderManager:
    return current_app.extensions["auth_manager"]


@api.app_errorhandler(AuthenticationError)
def authentication_error(error: AuthenticationError):
    current_app.logger.error("Authentication operation failed", exc_info=True)
    return jsonify({"error": "Authentication is unavailable. Please retry later."}), 503


@api.before_app_request
def require_authentication():
    # Only the static login shell and authentication bootstrap are public.
    if request.endpoint in {"static", "api.index"} and request.method in {"GET", "HEAD"}:
        return None
    g.login = _auth().get(request.cookies.get(COOKIE_NAME))
    public = request.endpoint in {
        "api.auth_session", "api.login", "api.auth_providers",
        "api.oauth_login", "api.oauth_callback",
    }
    if not public and (g.login is None or g.login.username is None):
        if _auth().is_anonymous:
            token, g.login = _auth().create("anonymous", request.cookies.get(COOKIE_NAME), provider="anonymous")
            g.new_session_token = token
        else:
            return jsonify({"error": "Authentication required."}), 401
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        csrf = request.headers.get("X-CSRF-Token", "")
        if g.login is None or not secrets.compare_digest(csrf.encode("utf-8"), g.login.csrf_token.encode("ascii")):
            return jsonify({"error": "Invalid CSRF token. Reload and try again."}), 403
    return None


@api.after_app_request
def authentication_headers(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["X-Frame-Options"] = "DENY"
    new_token = getattr(g, "new_session_token", None)
    if new_token:
        response.set_cookie(
            COOKIE_NAME, new_token, httponly=True, secure=current_app.config["AUTH_COOKIE_SECURE"],
            samesite="Lax", max_age=SESSION_SECONDS, path="/",
        )
    return response


def _session_response(
    username: str | None,
    encoded: str | None = None,
    provider: str | None = None,
):
    token, login_session = _auth().create(
        username, request.cookies.get(COOKIE_NAME), encoded=encoded, provider=provider,
    )
    is_anon = bool(_auth().is_anonymous and username == "anonymous")
    response = jsonify({
        "username": username,
        "csrf_token": login_session.csrf_token,
        "anonymous": is_anon,
    })
    response.set_cookie(
        COOKIE_NAME, token, httponly=True, secure=current_app.config["AUTH_COOKIE_SECURE"],
        samesite="Lax", max_age=SESSION_SECONDS if username is not None else 600, path="/",
    )
    return response


@api.get("/api/auth/providers")
def auth_providers():
    manager = _auth_manager()
    return jsonify({
        "anonymous": _auth().is_anonymous,
        "password_auth": manager.has_password_auth(),
        "sso_providers": manager.get_sso_providers(),
    })


@api.get("/api/auth/session")
def auth_session():
    if g.login is None or (_auth().is_anonymous and g.login.username is None):
        if _auth().is_anonymous:
            return _session_response("anonymous", provider="anonymous")
        return _session_response(None)
    return jsonify({
        "username": g.login.username,
        "csrf_token": g.login.csrf_token,
        "anonymous": bool(_auth().is_anonymous and g.login.username == "anonymous"),
    })


@api.post("/api/auth/login")
def login():
    request.max_content_length = 32 * 1024
    if not _auth().allow_login(request.remote_addr or "unknown"):
        response = jsonify({"error": "Too many login attempts. Try again in one minute."})
        response.headers["Retry-After"] = "60"
        return response, 429
    payload = request.get_json(silent=True)
    if (
        not isinstance(payload, dict) or set(payload) != {"username", "password"}
        or not isinstance(payload["username"], str) or not 1 <= len(payload["username"]) <= 150
        or not isinstance(payload["password"], str) or not 1 <= len(payload["password"]) <= MAX_PASSWORD_LENGTH
    ):
        return jsonify({"error": "Provide a username and password."}), 400
    manager = _auth_manager()
    identity = manager.authenticate_credentials(payload["username"], payload["password"])
    if identity is None:
        return jsonify({"error": "Invalid username or password."}), 401
    _auth().clear_attempts(request.remote_addr or "unknown")
    return _session_response(identity.username, encoded=identity.encoded_credential, provider=identity.provider)


@api.get("/api/auth/oauth/login")
def oauth_login():
    provider_id = request.args.get("provider")
    if not provider_id:
        return jsonify({"error": "Missing provider parameter."}), 400
    provider = _auth_manager().get_provider(provider_id)
    if provider is None or not provider.is_sso:
        return jsonify({"error": "Unknown or unsupported SSO provider."}), 404

    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    _auth().store_oauth_state(state, provider_id, nonce)

    redirect_uri = request.host_url.rstrip("/") + "/api/auth/oauth/callback"
    auth_url = provider.get_authorization_url(redirect_uri, state, nonce)
    return redirect(auth_url, code=302)


@api.get("/api/auth/oauth/callback")
def oauth_callback():
    error = request.args.get("error")
    if error:
        error_description = request.args.get("error_description", error)
        return jsonify({"error": f"OAuth authorization failed: {error_description}"}), 400

    state = request.args.get("state")
    code = request.args.get("code")
    if not state or not code:
        return jsonify({"error": "Missing code or state parameter."}), 400

    state_data = _auth().pop_oauth_state(state)
    if state_data is None:
        return jsonify({"error": "Invalid or expired OAuth state."}), 400

    provider_id, nonce = state_data
    provider = _auth_manager().get_provider(provider_id)
    if provider is None or not provider.is_sso:
        return jsonify({"error": "Unknown SSO provider."}), 400

    redirect_uri = request.host_url.rstrip("/") + "/api/auth/oauth/callback"
    identity = provider.validate_callback(code, redirect_uri, nonce=nonce)
    token, _ = _auth().create(identity.username, request.cookies.get(COOKIE_NAME), provider=identity.provider)

    response = redirect("/", code=302)
    response.set_cookie(
        COOKIE_NAME, token, httponly=True, secure=current_app.config["AUTH_COOKIE_SECURE"],
        samesite="Lax", max_age=SESSION_SECONDS, path="/",
    )
    return response


@api.post("/api/auth/logout")
def logout():
    _auth().revoke(request.cookies.get(COOKIE_NAME))
    response = jsonify({"logged_out": True})
    response.delete_cookie(
        COOKIE_NAME, path="/", httponly=True,
        secure=current_app.config["AUTH_COOKIE_SECURE"], samesite="Lax",
    )
    return response


def _settings() -> SettingsStore:
    return current_app.extensions["settings_store"]


def _default_line_buffer_size() -> int:
    return current_app.config["LINE_BUFFER_SIZE"]


def _line_buffer_size(value: object) -> int:
    if isinstance(value, str):
        try:
            value = int(value)
        except ValueError:
            pass
    return validate_line_buffer_size(value)


@api.errorhandler(SettingsError)
def settings_error(error: SettingsError):
    current_app.logger.error("Settings operation failed", exc_info=True)
    return jsonify({"error": f"{error} The current view was not changed."}), 503


@api.get("/api/saved-filters")
def get_saved_filters():
    return jsonify({"filters": _settings().list_filters()})


@api.delete("/api/saved-filters/<identifier>")
def delete_saved_filter(identifier: str):
    if not _settings().delete_filter(identifier):
        return jsonify({"error": "The saved filter no longer exists."}), 404
    return jsonify({"deleted": identifier})


def _filter_target(source: object, scope: str) -> FileIdentity:
    if not isinstance(source, dict) or not valid_filename(source.get("filename")):
        raise ValueError("Select a file for this filter scope.")
    if set(source) == {"filename", "kind"} and source["kind"] == "upload":
        if scope == "family":
            raise ValueError("Family scope requires a configured server file.")
        return FileIdentity.upload(source["filename"])
    if set(source) != {"filename", "locationId"}:
        raise ValueError("Provide a configured file or an upload.")
    location = next(
        (item for item in current_app.config["LOG_LOCATIONS"] if item.id == source["locationId"]), None,
    )
    if location is None:
        raise ValueError("Unknown log location.")
    filename = source["filename"]
    family = log_family(location, filename)
    if family is None:
        raise ValueError("The file is not allowed by this location.")
    if location.is_remote:
        target_name = family if scope == "family" else filename
        return FileIdentity.remote(location.id, target_name)
    return FileIdentity.server(location.base_path / (family if scope == "family" else filename))


@api.post("/api/saved-filters")
@api.put("/api/saved-filters/<identifier>")
def save_saved_filter(identifier: str | None = None):
    existing = None
    if identifier is not None:
        existing = next((item for item in _settings().list_filters() if item["id"] == identifier), None)
        if existing is None:
            return jsonify({"error": "The saved filter no longer exists."}), 404
    try:
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or set(payload) - {"name", "scope", "expression", "source"}:
            raise ValueError("Provide a name, scope and filter expression.")
        name, scope = payload.get("name"), payload.get("scope")
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 100:
            raise ValueError("Filter names must contain 1 to 100 characters.")
        if not isinstance(scope, str) or scope not in {"file", "family", "all"}:
            raise ValueError("Select file, family or all scope.")
        expression = validate_tree(payload.get("expression"))
        target = None
        if scope != "all":
            if existing and scope == existing["scope"] and "source" not in payload:
                target = FileIdentity(**existing["target"])
            else:
                target = _filter_target(payload.get("source"), scope)
        saved_id = identifier or uuid4().hex
        _settings().save_filter(saved_id, name.strip(), scope, target, expression, create=identifier is None)
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    return jsonify({
        "id": saved_id, "name": name.strip(), "scope": scope,
        "target": asdict(target) if target else None, "expression": payload["expression"],
    }), 201 if identifier is None else 200


@api.get("/api/parser-formats")
def get_parser_formats():
    return jsonify({"formats": _settings().list_parsers()})


@api.get("/api/parser-formats/<format_id>")
def get_parser_format(format_id: str):
    try:
        return jsonify(_settings().get_parser(format_id).to_dict())
    except ValueError as error:
        return jsonify({"error": str(error)}), 404


@api.post("/api/parser-formats")
@api.put("/api/parser-formats/<format_id>")
def save_parser_format(format_id: str | None = None):
    try:
        parser = parser_definition(request.get_json(silent=True), format_id or uuid4().hex)
        _settings().save_parser(parser, create=format_id is None)
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    return jsonify(parser.to_dict()), 201 if format_id is None else 200


@api.post("/api/parser-formats/preview")
def preview_parser_format():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or set(payload) != {"parser", "text"}:
        return jsonify({"error": "Provide a parser definition and test text."}), 400
    text = payload["text"]
    if not isinstance(text, str) or len(text) > 100_000:
        return jsonify({"error": "Test text must be at most 100,000 characters."}), 400
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n") if text else []
    if lines and lines[-1] == "":
        lines.pop()
    if len(lines) > 100:
        return jsonify({"error": "Test at most 100 lines at a time."}), 400
    try:
        parser = parser_definition(payload["parser"], "preview")
        results = []
        for number, line in enumerate(lines, start=1):
            parsed, diagnostic, suggested_timestamp_format = parse_log_line_with_diagnostic(line, parser)
            result = {
                "number": number,
                "text": line,
                "parsed": parsed.to_dict() if parsed else None,
                "diagnostic": diagnostic,
            }
            if suggested_timestamp_format:
                result["suggested_timestamp_format"] = suggested_timestamp_format
            results.append(result)
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    return jsonify({"lines": results})


@api.get("/")
def index():
    frontend_dist: Path = current_app.config["FRONTEND_DIST"]
    index_file = frontend_dist / "index.html"
    if not index_file.is_file():
        return (
            "Frontend assets are not built. Run `npm run build` in src/frontend.",
            503,
        )
    return send_from_directory(frontend_dist, "index.html")


@api.post("/api/log")
def upload_log():
    uploaded_file = request.files.get("file")
    if uploaded_file is None or not uploaded_file.filename:
        return jsonify({"error": "Select a plain-text log file to load."}), 400

    try:
        identity = FileIdentity.upload(uploaded_file.filename)
        saved = _settings().get_file_settings(identity, _default_line_buffer_size())
        parser_format = (
            request.form["parser_format"]
            if "parser_format" in request.form else saved.parser_format
        )
        line_buffer_size = (
            _line_buffer_size(request.form["line_buffer_size"])
            if "line_buffer_size" in request.form else saved.line_buffer_size
        )
        view = read_log_file(
            uploaded_file.stream, uploaded_file.filename, parser_format=_settings().get_parser(parser_format),
            line_limit=line_buffer_size,
        )
    except UnicodeDecodeError:
        return jsonify({"error": "The selected file is not valid UTF-8 text."}), 400
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    except OSError:
        return jsonify({"error": "The selected file could not be read."}), 400

    if {"parser_format", "line_buffer_size"} & request.form.keys():
        _settings().save_file_settings(
            identity, FileSettings(parser_format, line_buffer_size), _default_line_buffer_size(),
        )
    return _replace_view(view, identity)


def _replace_view(
    view: LogView, identity: FileIdentity, family: FileIdentity | None = None, *, live: bool = False,
    location: LogLocation | None = None,
):
    global _current_view
    with _view_lock:
        _current_view = view

    payload = view.to_dict()
    if location is not None:
        payload["location"] = {"id": location.id, "name": location.name}
    if live:
        payload["live"] = True
    payload["filter_context"] = {
        "file": asdict(identity), "family": asdict(family) if family else None,
    }
    return jsonify(payload)


def _list_location_files(location: LogLocation):
    error = None
    files = ()
    try:
        files = list_files(location)
    except OSError:
        error = "This location could not be listed. Check its path and read permissions."
    except RemoteError as remote_error:
        error = f"Remote location error: {remote_error}"
    except ConfigurationError as configuration_error:
        error = str(configuration_error)
    return files, error


@api.get("/api/locations")
def get_locations():
    locations: tuple[LogLocation, ...] = current_app.config["LOG_LOCATIONS"]
    result = []
    for location in locations:
        error = None
        files = ()
        if not location.is_remote:
            files, error = _list_location_files(location)
        result.append({
            "id": location.id,
            "name": location.name,
            "base_path": str(location.base_path),
            "files": [file.to_dict() for file in files],
            "error": error,
            "is_remote": location.is_remote,
        })
    return jsonify({"locations": result})


@api.get("/api/locations/<location_id>/files")
def get_location_files(location_id: str):
    locations: tuple[LogLocation, ...] = current_app.config["LOG_LOCATIONS"]
    location = next((item for item in locations if item.id == location_id), None)
    if location is None:
        return jsonify({"error": "Unknown log location."}), 404
    files, error = _list_location_files(location)
    return jsonify({
        "id": location.id,
        "files": [file.to_dict() for file in files],
        "error": error,
    })


@api.post("/api/locations/<location_id>/log")
def load_location_log(location_id: str):
    locations: tuple[LogLocation, ...] = current_app.config["LOG_LOCATIONS"]
    location = next((item for item in locations if item.id == location_id), None)
    if location is None:
        return jsonify({"error": "Unknown log location."}), 404
    payload = request.get_json(silent=True)
    if (
        not isinstance(payload, dict)
        or "filename" not in payload
        or set(payload) - {"filename", "parser_format", "line_buffer_size"}
        or not valid_filename(payload["filename"])
    ):
        return jsonify({"error": "Provide a single filename, without a path."}), 400
    try:
        path = resolve_file(location, payload["filename"])
        family = log_family(location, payload["filename"])
        if family is None:
            raise FileUnavailableError("The selected file no longer matches this location.")
        if location.is_remote:
            identity = FileIdentity.remote(location.id, family)
            file_identity = FileIdentity.remote(location.id, payload["filename"])
        else:
            identity = FileIdentity.server(location.base_path / family)
            file_identity = FileIdentity.server(path)

        saved = _settings().get_file_settings(identity, _default_line_buffer_size())
        parser_format = (
            payload["parser_format"]
            if "parser_format" in payload else saved.parser_format
        )
        line_buffer_size = (
            _line_buffer_size(payload["line_buffer_size"])
            if "line_buffer_size" in payload else saved.line_buffer_size
        )
        live = is_live_file(location, payload["filename"])
        if location.is_remote:
            view = read_remote_log(
                location,
                payload["filename"],
                parser_format=_settings().get_parser(parser_format),
                line_limit=line_buffer_size,
                tail=live,
            )
        else:
            view = read_log_path(
                path, _settings().get_parser(parser_format), live, line_buffer_size,
            )
    except (FileUnavailableError, FileNotFoundError, NotADirectoryError, RemoteNotFoundError):
        return jsonify({"error": "The selected file is unavailable or not allowed by this location."}), 404
    except (RemoteAuthenticationError, RemotePermissionError) as error:
        return jsonify({"error": f"Remote access denied: {error}"}), 403
    except RemoteConnectionError as error:
        return jsonify({"error": f"Remote agent connection error: {error}"}), 503
    except RemoteError as error:
        return jsonify({"error": f"Remote error: {error}"}), 400
    except UnicodeDecodeError:
        return jsonify({"error": "The selected file is not valid UTF-8 text."}), 400
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    except OSError:
        return jsonify({"error": "The selected file could not be read. Check its read permissions."}), 400
    if {"parser_format", "line_buffer_size"} & payload.keys():
        _settings().save_file_settings(
            identity, FileSettings(parser_format, line_buffer_size), _default_line_buffer_size(),
        )
    return _replace_view(view, file_identity, identity, live=live, location=location)
