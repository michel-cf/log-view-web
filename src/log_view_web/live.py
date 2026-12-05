from threading import Event, Lock
import secrets

from flask import Flask, request
from flask_socketio import ConnectionRefusedError, SocketIO

from .auth import AuthenticationError, AuthStore, COOKIE_NAME
from .config import SocketIOSettings
from .file_sources import is_live_file, resolve_file, valid_filename
from .log_reader import TailReader, validate_line_buffer_size
from .settings import SettingsError


def init_live(app: Flask, settings: SocketIOSettings = SocketIOSettings()) -> SocketIO:
    socketio = SocketIO(
        app, async_mode="threading", async_handlers=False,
        message_queue=settings.message_queue, channel=settings.channel,
    )
    subscriptions: dict[str, Event] = {}
    lock = Lock()
    auth_store: AuthStore = app.extensions["auth_store"]

    def authorized(token: str | None) -> bool:
        try:
            login = auth_store.get(token)
        except AuthenticationError:
            app.logger.exception("Live authentication could not be read")
            return False
        return login is not None and login.username is not None

    def expire(sid: str) -> None:
        stop(sid)
        socketio.emit("auth_expired", {"error": "Authentication required."}, to=sid)
        socketio.server.disconnect(sid, namespace="/")

    @socketio.on("connect")
    def connect(auth=None):
        try:
            login = auth_store.get(request.cookies.get(COOKIE_NAME))
        except AuthenticationError:
            app.logger.exception("Live authentication could not be read")
            raise ConnectionRefusedError("Authentication unavailable.", {"code": "authentication_unavailable"})
        csrf = auth.get("csrf_token") if isinstance(auth, dict) else None
        if not (
            login is not None and login.username is not None and isinstance(csrf, str)
            and secrets.compare_digest(csrf.encode("utf-8"), login.csrf_token.encode("ascii"))
        ):
            raise ConnectionRefusedError("Authentication required.", {"code": "authentication_required"})

    def stop(sid: str) -> None:
        with lock:
            previous = subscriptions.pop(sid, None)
            if previous:
                previous.set()

    @socketio.on("disconnect")
    def disconnect(reason=None):
        stop(request.sid)

    @socketio.on("tail_stop")
    def tail_stop():
        if not authorized(request.cookies.get(COOKIE_NAME)):
            expire(request.sid)
            return
        stop(request.sid)

    @socketio.on("tail_subscribe")
    def subscribe(payload):
        sid = request.sid
        token = request.cookies.get(COOKIE_NAME)
        if not authorized(token):
            expire(sid)
            return
        stop(sid)
        subscription = payload.get("subscription") if isinstance(payload, dict) else None

        def report(message: str) -> None:
            socketio.emit("tail_error", {"subscription": subscription, "error": message}, to=sid)

        try:
            if (
                not isinstance(payload, dict)
                or set(payload) != {
                    "locationId", "filename", "parser_format", "line_buffer_size", "subscription",
                }
                or not valid_filename(payload.get("filename"))
                or not isinstance(subscription, int)
                or isinstance(subscription, bool)
            ):
                raise ValueError("Provide a configured main log file and subscription.")
            location = next(
                (item for item in app.config["LOG_LOCATIONS"] if item.id == payload["locationId"]), None,
            )
            if location is None:
                raise ValueError("Unknown log location.")
            filename = payload["filename"]
            if not is_live_file(location, filename):
                raise ValueError("Live tail is only available for main, uncompressed log files.")
            parser = app.extensions["settings_store"].get_parser(payload["parser_format"])
            line_buffer_size = validate_line_buffer_size(payload["line_buffer_size"])
        except (ValueError, OSError) as error:
            report(str(error))
            return
        except SettingsError:
            app.logger.exception("Live tail settings could not be read")
            report("Live tail settings could not be read. Reload the file to retry.")
            return

        stopped = Event()
        with lock:
            subscriptions[sid] = stopped

        def follow_remote() -> None:
            from .remote_client import RemoteLogClient, RemoteError, RemoteAuthenticationError, RemotePermissionError
            from .log_reader import LogLine, TailUpdate
            from .log_parser import parse_log_line

            completed = 0

            try:
                with RemoteLogClient(location) as client:
                    stream = client.stream_tail(
                        filename, from_line=0, line_limit=line_buffer_size, cancel_event=stopped
                    )
                    for chunk in stream:
                        if stopped.is_set():
                            break
                        if not authorized(token):
                            expire(sid)
                            return
                        if chunk.reset:
                            completed = 0
                        replace_from = (
                            chunk.replace_from
                            if chunk.replace_from > 0
                            else (1 if chunk.reset else completed + 1)
                        )
                        parsed_lines = [
                            LogLine(replace_from + i, text, parse_log_line(text, parser))
                            for i, text in enumerate(chunk.lines)
                        ]
                        if parsed_lines:
                            completed = parsed_lines[-1].number

                        total = chunk.total_lines if chunk.total_lines > 0 else completed
                        emitted_lines = parsed_lines[-line_buffer_size:]
                        if emitted_lines and not (chunk.reset or replace_from == 1):
                            emitted_lines = [line for line in emitted_lines if line.number >= replace_from]

                        update = TailUpdate(
                            tuple(emitted_lines),
                            total,
                            chunk.reset,
                            replace_from,
                            line_buffer_size,
                        )
                        if not stopped.is_set():
                            socketio.emit("tail_update", {
                                **update.to_dict(), "subscription": subscription,
                            }, to=sid)
            except (RemoteAuthenticationError, RemotePermissionError) as error:
                if not stopped.is_set():
                    report(f"Remote access denied: {error}")
            except RemoteError as error:
                if not stopped.is_set():
                    report(f"Remote live tail error: {error}. Reload the file to retry.")
            except Exception as error:
                if not stopped.is_set():
                    report(f"Live tail stopped: {error}. Reload the file to retry.")
            finally:
                with lock:
                    if subscriptions.get(sid) is stopped:
                        subscriptions.pop(sid)

        def follow() -> None:
            reader = TailReader(parser, line_buffer_size)
            unavailable = False
            try:
                while not stopped.is_set():
                    if not authorized(token):
                        expire(sid)
                        return
                    try:
                        path = resolve_file(location, filename)
                        update = reader.read(path)
                        if not authorized(token):
                            expire(sid)
                            return
                        if not stopped.is_set():
                            if update is not None:
                                socketio.emit("tail_update", {
                                    **update.to_dict(), "subscription": subscription,
                                }, to=sid)
                            elif unavailable:
                                socketio.emit("tail_status", {"subscription": subscription}, to=sid)
                        unavailable = False
                    except (FileNotFoundError, NotADirectoryError):
                        # Rotation may briefly remove the main path. Keep following its name.
                        if not unavailable and not stopped.is_set():
                            report("Waiting for the main log file to reappear.")
                        unavailable = True
                    except (OSError, ValueError) as error:
                        if not stopped.is_set():
                            report(f"Live tail stopped: {error}. Reload the file to retry.")
                        return
                    stopped.wait(app.config.get("TAIL_INTERVAL", 0.5))
            finally:
                with lock:
                    if subscriptions.get(sid) is stopped:
                        subscriptions.pop(sid)

        if location.is_remote:
            socketio.start_background_task(follow_remote)
        else:
            socketio.start_background_task(follow)

    return socketio
