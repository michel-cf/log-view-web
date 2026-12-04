from dataclasses import asdict
from pathlib import Path
from threading import Lock
from uuid import uuid4

from flask import Blueprint, current_app, jsonify, request, send_from_directory

from .config import ConfigurationError, LogLocation
from .file_sources import FileUnavailableError, is_live_file, list_files, log_family, resolve_file, valid_filename
from .log_reader import LogView, read_log_file, read_log_path, validate_line_buffer_size
from .log_parser import parser_definition, parse_log_line
from .settings import FileIdentity, FileSettings, SettingsError, SettingsStore
from .saved_filters import validate_tree


api = Blueprint("api", __name__)
_current_view: LogView | None = None
_view_lock = Lock()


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
            parsed = parse_log_line(line, parser)
            results.append({"number": number, "text": line, "parsed": parsed.to_dict() if parsed else None})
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
):
    global _current_view
    with _view_lock:
        _current_view = view

    payload = view.to_dict()
    if live:
        payload["live"] = True
    payload["filter_context"] = {
        "file": asdict(identity), "family": asdict(family) if family else None,
    }
    return jsonify(payload)


@api.get("/api/locations")
def get_locations():
    locations: tuple[LogLocation, ...] = current_app.config["LOG_LOCATIONS"]
    result = []
    for location in locations:
        error = None
        files = ()
        try:
            files = list_files(location)
        except OSError:
            error = "This location could not be listed. Check its path and read permissions."
        except ConfigurationError as configuration_error:
            error = str(configuration_error)
        result.append({
            "id": location.id,
            "name": location.name,
            "base_path": str(location.base_path),
            "files": [file.to_dict() for file in files],
            "error": error,
        })
    return jsonify({"locations": result})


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
        identity = FileIdentity.server(location.base_path / family)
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
        view = read_log_path(
            path, _settings().get_parser(parser_format), live, line_buffer_size,
        )
    except (FileUnavailableError, FileNotFoundError, NotADirectoryError):
        return jsonify({"error": "The selected file is unavailable or not allowed by this location."}), 404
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
    return _replace_view(view, FileIdentity.server(path), identity, live=live)
