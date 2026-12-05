from collections.abc import Iterator
from dataclasses import dataclass
import logging
from pathlib import Path
import ssl
import threading
import time
from typing import Any

import grpc

from .config import LogLocation
from .file_sources import SourceFile, log_family, valid_filename, _natural_key
from .proto import remote_pb2, remote_pb2_grpc

logger = logging.getLogger(__name__)


class RemoteError(Exception):
    pass


class RemoteAuthenticationError(RemoteError):
    pass


class RemotePermissionError(RemoteError):
    pass


class RemoteNotFoundError(RemoteError):
    pass


class RemoteConnectionError(RemoteError):
    pass


@dataclass(frozen=True, slots=True)
class RemoteTailChunk:
    lines: tuple[str, ...]
    total_lines: int
    reset: bool
    replace_from: int


def _map_rpc_error(error: grpc.RpcError) -> RemoteError:
    if isinstance(error, grpc.Call):
        code = error.code()
        details = error.details() or ""
        if code == grpc.StatusCode.UNAUTHENTICATED:
            return RemoteAuthenticationError(f"Authentication failed: {details}")
        if code == grpc.StatusCode.PERMISSION_DENIED:
            return RemotePermissionError(f"Permission denied: {details}")
        if code == grpc.StatusCode.NOT_FOUND:
            return RemoteNotFoundError(f"Remote file not found: {details}")
        if code in (grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED):
            return RemoteConnectionError(f"Remote agent connection error ({code.name}): {details}")
        return RemoteError(f"Remote gRPC error ({code.name}): {details}")
    return RemoteError(str(error))


class RemoteLogClient:
    def __init__(self, location: LogLocation) -> None:
        if location.type != "remote" or not location.host:
            raise ValueError(f"Location {location.id} is not a remote location.")
        self.location = location
        self._channel: grpc.Channel | None = None
        self._stub: remote_pb2_grpc.RemoteLogServiceStub | None = None

    @property
    def metadata(self) -> tuple[tuple[str, str], ...]:
        if self.location.auth_key:
            return (("x-auth-key", self.location.auth_key),)
        return ()

    def _get_channel(self) -> grpc.Channel:
        if self._channel is not None:
            return self._channel

        host = self.location.host or "127.0.0.1:50051"
        is_insecure = host.startswith("insecure://")
        if is_insecure:
            host = host.removeprefix("insecure://")
            self._channel = grpc.insecure_channel(host)
            return self._channel

        if self.location.tls_ca_cert:
            ca_path = Path(self.location.tls_ca_cert)
            if not ca_path.is_file():
                raise RemoteConnectionError(f"TLS CA certificate file not found: {ca_path}")
            root_certs = ca_path.read_bytes()
            creds = grpc.ssl_channel_credentials(root_certificates=root_certs)
            options = [("grpc.ssl_target_name_override", "localhost")] if self.location.insecure_skip_verify else None
            self._channel = grpc.secure_channel(host, creds, options=options)
            return self._channel

        if self.location.insecure_skip_verify:
            # Pin remote self-signed server certificate securely without fallback to plaintext
            try:
                target_host, _, target_port = host.partition(":")
                port = int(target_port) if target_port else 50051
                cert_pem = ssl.get_server_certificate((target_host, port), timeout=self.location.timeout)
                root_certs = cert_pem.encode("utf-8")
                creds = grpc.ssl_channel_credentials(root_certificates=root_certs)
                options = [("grpc.ssl_target_name_override", "localhost")]
                self._channel = grpc.secure_channel(host, creds, options=options)
                return self._channel
            except Exception as error:
                raise RemoteConnectionError(
                    f"Failed to fetch remote TLS certificate from {host} for certificate pinning: {error}"
                ) from error

        creds = grpc.ssl_channel_credentials()
        self._channel = grpc.secure_channel(host, creds)
        return self._channel

    def _get_stub(self) -> remote_pb2_grpc.RemoteLogServiceStub:
        if self._stub is None:
            self._stub = remote_pb2_grpc.RemoteLogServiceStub(self._get_channel())
        return self._stub

    def close(self) -> None:
        if self._channel is not None:
            self._channel.close()
            self._channel = None
            self._stub = None

    def __enter__(self) -> "RemoteLogClient":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def get_status(self) -> dict[str, Any]:
        stub = self._get_stub()
        try:
            resp: remote_pb2.StatusResponse = stub.GetStatus(
                remote_pb2.StatusRequest(),
                metadata=self.metadata,
                timeout=self.location.timeout,
            )
            return {
                "version": resp.version,
                "os": resp.os,
                "arch": resp.arch,
                "base_dir": resp.base_dir,
                "uptime_seconds": resp.uptime_seconds,
            }
        except grpc.RpcError as error:
            raise _map_rpc_error(error) from error

    def list_files(self) -> tuple[SourceFile, ...]:
        stub = self._get_stub()
        try:
            resp: remote_pb2.ListFilesResponse = stub.ListFiles(
                remote_pb2.ListFilesRequest(),
                metadata=self.metadata,
                timeout=self.location.timeout,
            )
        except grpc.RpcError as error:
            raise _map_rpc_error(error) from error

        files: dict[str, SourceFile] = {}
        rolled: dict[str, list[SourceFile]] = {}

        for file_info in resp.files:
            if not valid_filename(file_info.name):
                continue
            parent = log_family(self.location, file_info.name)
            if parent is None:
                continue
            file = SourceFile(file_info.name, file_info.size if file_info.size >= 0 else None)
            if parent == file_info.name:
                files[file_info.name] = file
            else:
                rolled.setdefault(parent, []).append(file)

        for parent, children in rolled.items():
            active = files.get(parent)
            files[parent] = SourceFile(
                parent,
                active.size if active else None,
                tuple(sorted(children, key=lambda f: (_natural_key(f), f.name))),
            )

        return tuple(files[name] for name in sorted(files))

    def fetch_snapshot(
        self, filename: str, line_limit: int = 10000, tail: bool = False
    ) -> tuple[tuple[str, ...], bool, int]:
        if not valid_filename(filename) or log_family(self.location, filename) is None:
            raise RemotePermissionError(f"Access to file {filename!r} is not allowed by this location.")

        stub = self._get_stub()
        try:
            req = remote_pb2.ReadSnapshotRequest(
                filename=filename,
                line_limit=line_limit,
                tail=tail,
            )
            lines: list[str] = []
            truncated = False
            total_lines = 0

            stream = stub.ReadSnapshot(req, metadata=self.metadata, timeout=self.location.timeout)
            for chunk in stream:
                lines.extend(chunk.lines)
                truncated = chunk.truncated
                total_lines = chunk.total_lines

            return tuple(lines), truncated, total_lines
        except grpc.RpcError as error:
            raise _map_rpc_error(error) from error

    def stream_tail(
        self,
        filename: str,
        from_line: int = 0,
        line_limit: int = 10000,
        max_retries: int = 5,
        cancel_event: Any = None,
    ) -> Iterator[RemoteTailChunk]:
        if not valid_filename(filename) or log_family(self.location, filename) is None:
            raise RemotePermissionError(f"Access to file {filename!r} is not allowed by this location.")

        retries = 0
        backoff = 0.5
        last_total_lines = from_line

        while True:
            if cancel_event is not None and cancel_event.is_set():
                return
            try:
                stub = self._get_stub()
                req = remote_pb2.FollowLogRequest(
                    filename=filename,
                    from_line=from_line,
                    line_limit=line_limit,
                )
                stream = stub.FollowLog(req, metadata=self.metadata)

                def _watch_cancel(call: Any) -> None:
                    while cancel_event and not cancel_event.is_set():
                        if cancel_event.wait(0.2):
                            break
                    try:
                        call.cancel()
                    except Exception:
                        pass

                watcher = None
                if cancel_event is not None:
                    watcher = threading.Thread(target=_watch_cancel, args=(stream,), daemon=True)
                    watcher.start()

                for chunk in stream:
                    if cancel_event is not None and cancel_event.is_set():
                        return
                    retries = 0
                    backoff = 0.5
                    if chunk.total_lines > 0:
                        last_total_lines = chunk.total_lines
                    yield RemoteTailChunk(
                        lines=tuple(chunk.lines),
                        total_lines=chunk.total_lines,
                        reset=chunk.reset,
                        replace_from=chunk.replace_from,
                    )
                return
            except grpc.RpcError as error:
                if cancel_event is not None and cancel_event.is_set():
                    return
                mapped = _map_rpc_error(error)
                if isinstance(mapped, (RemoteAuthenticationError, RemotePermissionError, RemoteNotFoundError)):
                    raise mapped from error

                retries += 1
                if retries > max_retries:
                    raise mapped from error

                logger.warning(
                    "Remote tail connection lost for %s (%s). Retrying in %.1fs (attempt %d/%d)...",
                    filename,
                    mapped,
                    backoff,
                    retries,
                    max_retries,
                )
                time.sleep(backoff)
                backoff = min(backoff * 2.0, 10.0)
                # Re-establish channel and resume from last total lines
                from_line = last_total_lines
                self.close()


def list_remote_files(location: LogLocation) -> tuple[SourceFile, ...]:
    with RemoteLogClient(location) as client:
        return client.list_files()


def fetch_remote_snapshot(
    location: LogLocation, filename: str, line_limit: int = 10000, tail: bool = False
) -> tuple[tuple[str, ...], bool, int]:
    with RemoteLogClient(location) as client:
        return client.fetch_snapshot(filename, line_limit=line_limit, tail=tail)
