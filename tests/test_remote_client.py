from concurrent import futures
import re
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import grpc
import pytest

from log_view_web.config import ConfigurationError, LogLocation, RolledFileRule, load_configuration
from log_view_web.file_sources import SourceFile, list_files, resolve_file
from log_view_web.log_reader import read_remote_log
from log_view_web.proto import remote_pb2, remote_pb2_grpc
from log_view_web.remote_client import (
    RemoteAuthenticationError,
    RemoteConnectionError,
    RemoteLogClient,
    RemoteNotFoundError,
    RemotePermissionError,
    fetch_remote_snapshot,
    list_remote_files,
)


class MockRemoteLogServicer(remote_pb2_grpc.RemoteLogServiceServicer):
    def __init__(self, auth_key: str = "valid-secret"):
        self.auth_key = auth_key

    def _check_auth(self, context):
        metadata = dict(context.invocation_metadata())
        token = metadata.get("x-auth-key") or metadata.get("auth-key")
        if token != self.auth_key:
            context.abort(grpc.StatusCode.UNAUTHENTICATED, "invalid auth key")

    def ListFiles(self, request, context):
        self._check_auth(context)
        return remote_pb2.ListFilesResponse(
            files=[
                remote_pb2.FileInfo(name="app.log", size=1024, mod_time_ns=1000, is_dir=False),
                remote_pb2.FileInfo(name="app.log.1", size=2048, mod_time_ns=900, is_dir=False),
                remote_pb2.FileInfo(name="app.log.2.gz", size=512, mod_time_ns=800, is_dir=False),
                remote_pb2.FileInfo(name="other.log", size=256, mod_time_ns=1100, is_dir=False),
            ]
        )

    def ReadSnapshot(self, request, context):
        self._check_auth(context)
        if request.filename == "../etc/passwd":
            context.abort(grpc.StatusCode.PERMISSION_DENIED, "path traversal forbidden")
        if request.filename == "missing.log":
            context.abort(grpc.StatusCode.NOT_FOUND, "file not found")

        lines = [
            "2026-12-05 12:00:00.000 [INFO] [TX-100] Application started",
            "2026-12-05 12:00:01.000 [DEBUG] [TX-100] Initializing modules",
            "2026-12-05 12:00:02.000 [WARN] [TX-101] Cache warmup took 150ms",
        ]
        limit = request.line_limit if request.line_limit > 0 else 1000
        truncated = len(lines) > limit
        yield remote_pb2.ReadSnapshotResponse(
            lines=lines[:limit],
            truncated=truncated,
            total_lines=len(lines),
        )

    def FollowLog(self, request, context):
        self._check_auth(context)
        if request.filename == "forbidden.log":
            context.abort(grpc.StatusCode.PERMISSION_DENIED, "forbidden")

        yield remote_pb2.LogChunkResponse(
            lines=["2026-12-05 12:00:00 [INFO] live initial"],
            total_lines=1,
            reset=False,
            replace_from=1,
        )
        yield remote_pb2.LogChunkResponse(
            lines=["2026-12-05 12:00:05 [INFO] live appended"],
            total_lines=2,
            reset=False,
            replace_from=2,
        )

    def GetStatus(self, request, context):
        self._check_auth(context)
        return remote_pb2.StatusResponse(
            version="0.1.0",
            os="linux",
            arch="amd64",
            base_dir="/var/log",
            uptime_seconds=3600,
        )


@pytest.fixture
def grpc_mock_server():
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=4))
    remote_pb2_grpc.add_RemoteLogServiceServicer_to_server(MockRemoteLogServicer("secret-key"), server)
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    yield f"insecure://127.0.0.1:{port}"
    server.stop(grace=None)


def test_remote_location_configuration(tmp_path: Path):
    yaml_content = """
locations:
  - id: remote-node-1
    name: Production Node 1
    type: remote
    host: 10.0.0.1:50051
    auth_key: test-token-123
    insecure_skip_verify: true
    timeout: 5.0
    selectors:
      - '.*\\.log'
    rolled_files:
      - pattern: '(?P<base>.+\\.log)\\.\\d+'
        log_file: '\\g<base>'
"""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml_content, encoding="utf-8")

    app_config = load_configuration(config_file)
    assert len(app_config.locations) == 1
    loc = app_config.locations[0]
    assert loc.id == "remote-node-1"
    assert loc.name == "Production Node 1"
    assert loc.is_remote
    assert loc.host == "10.0.0.1:50051"
    assert loc.auth_key == "test-token-123"
    assert loc.insecure_skip_verify is True
    assert loc.timeout == 5.0


def test_remote_client_auth_failure(grpc_mock_server: str):
    location = LogLocation(
        id="remote-test",
        name="Remote Test",
        base_path=Path("/"),
        selectors=(re.compile(r".*\.log"),),
        type="remote",
        host=grpc_mock_server,
        auth_key="wrong-secret",
    )

    with pytest.raises(RemoteAuthenticationError):
        list_remote_files(location)


def test_remote_client_list_files(grpc_mock_server: str):
    location = LogLocation(
        id="remote-test",
        name="Remote Test",
        base_path=Path("/"),
        selectors=(re.compile(r".*\.log.*"),),
        rolled_files=(
            RolledFileRule(re.compile(r"(?P<base>.+\.log)\.\d+(?:\.gz)?"), r"\g<base>"),
        ),
        type="remote",
        host=grpc_mock_server,
        auth_key="secret-key",
    )

    files = list_files(location)
    assert len(files) == 2
    app_log = next(f for f in files if f.name == "app.log")
    assert app_log.size == 1024
    assert len(app_log.rolled_files) == 2
    assert [rf.name for rf in app_log.rolled_files] == ["app.log.1", "app.log.2.gz"]

    other_log = next(f for f in files if f.name == "other.log")
    assert other_log.size == 256
    assert len(other_log.rolled_files) == 0


def test_remote_client_fetch_snapshot_and_parse(grpc_mock_server: str):
    location = LogLocation(
        id="remote-test",
        name="Remote Test",
        base_path=Path("/"),
        selectors=(re.compile(r".*\.log"),),
        type="remote",
        host=grpc_mock_server,
        auth_key="secret-key",
    )

    lines, truncated, total_lines = fetch_remote_snapshot(location, "app.log", line_limit=10)
    assert len(lines) == 3
    assert total_lines == 3
    assert not truncated

    view = read_remote_log(location, "app.log")
    assert view.filename == "app.log"
    assert len(view.lines) == 3
    assert view.total_lines == 3
    assert view.lines[0].text.startswith("2026-12-05 12:00:00.000")


def test_remote_client_stream_tail(grpc_mock_server: str):
    location = LogLocation(
        id="remote-test",
        name="Remote Test",
        base_path=Path("/"),
        selectors=(re.compile(r".*\.log"),),
        type="remote",
        host=grpc_mock_server,
        auth_key="secret-key",
    )

    with RemoteLogClient(location) as client:
        chunks = list(client.stream_tail("app.log", from_line=0))
        assert len(chunks) == 2
        assert chunks[0].lines == ("2026-12-05 12:00:00 [INFO] live initial",)
        assert chunks[1].lines == ("2026-12-05 12:00:05 [INFO] live appended",)


def test_remote_client_permission_and_not_found(grpc_mock_server: str):
    location = LogLocation(
        id="remote-test",
        name="Remote Test",
        base_path=Path("/"),
        selectors=(re.compile(r".*"),),
        type="remote",
        host=grpc_mock_server,
        auth_key="secret-key",
    )

    with pytest.raises(RemotePermissionError):
        fetch_remote_snapshot(location, "../etc/passwd")

    with pytest.raises(RemoteNotFoundError):
        fetch_remote_snapshot(location, "missing.log")


def test_remote_client_e2e_with_go_agent(tmp_path: Path):
    # Find free port
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    app_log = log_dir / "server.log"
    app_log.write_text("2026-12-05 12:00:00 [INFO] Go Agent E2E Test\n2026-12-05 12:00:01 [WARN] Warning line\n", encoding="utf-8")

    bin_dir = Path(__file__).resolve().parent.parent / "bin"
    binary_name = "log-view-agent-windows-amd64.exe" if sys.platform == "win32" else "log-view-agent"
    agent_bin = bin_dir / binary_name
    if not agent_bin.is_file():
        pytest.skip("Go log-view-agent binary not yet built")

    proc = subprocess.Popen(
        [
            str(agent_bin),
            "--listen", f"127.0.0.1:{port}",
            "--auth-key", "e2e-token",
            "--base-dir", str(log_dir),
            "--insecure",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    try:
        time.sleep(0.5)

        location = LogLocation(
            id="e2e-node",
            name="E2E Node",
            base_path=Path("/"),
            selectors=(re.compile(r".*\.log"),),
            type="remote",
            host=f"insecure://127.0.0.1:{port}",
            auth_key="e2e-token",
        )

        files = list_files(location)
        assert len(files) == 1
        assert files[0].name == "server.log"

        view = read_remote_log(location, "server.log")
        assert len(view.lines) == 2
        assert view.lines[0].text == "2026-12-05 12:00:00 [INFO] Go Agent E2E Test"
    finally:
        proc.terminate()
        proc.wait(timeout=5)


def test_missing_tls_ca_cert_raises_configuration_error(tmp_path: Path):
    yaml_content = f"""
locations:
  - id: remote-node-tls
    name: TLS Node
    type: remote
    host: 127.0.0.1:50051
    auth_key: secret
    tls_ca_cert: {tmp_path / "non_existent_ca.crt"}
    selectors:
      - ".*\\\\.log"
"""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml_content, encoding="utf-8")
    with pytest.raises(ConfigurationError, match="tls_ca_cert file not found"):
        load_configuration(config_file)


def test_file_identity_remote_keying():
    from log_view_web.settings import FileIdentity
    id1 = FileIdentity.remote("node-1", "app.log")
    id2 = FileIdentity.remote("node-2", "app.log")
    assert id1.key == "remote://node-1/app.log"
    assert id2.key == "remote://node-2/app.log"
    assert id1 != id2


def test_remote_locations_listing_and_files_endpoint(grpc_mock_server: str, tmp_path: Path):
    from log_view_web import create_app
    yaml_content = f"""
locations:
  - id: remote-node-lazy
    name: Lazy Remote Node
    type: remote
    host: {grpc_mock_server}
    auth_key: secret-key
    selectors:
      - ".*\\\\.log"
"""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml_content, encoding="utf-8")
    app = create_app(config_file)
    client = app.test_client()

    # GET /api/locations should not list remote files upfront
    resp = client.get("/api/locations")
    assert resp.status_code == 200
    locations = resp.json["locations"]
    assert len(locations) == 1
    assert locations[0]["id"] == "remote-node-lazy"
    assert locations[0]["is_remote"] is True
    assert locations[0]["files"] == []
    assert locations[0]["error"] is None

    # GET /api/locations/<id>/files should load the files on demand
    files_resp = client.get("/api/locations/remote-node-lazy/files")
    assert files_resp.status_code == 200
    assert files_resp.json["id"] == "remote-node-lazy"
    assert len(files_resp.json["files"]) > 0
    assert any(f["name"] == "app.log" for f in files_resp.json["files"])
    assert files_resp.json["error"] is None

    # Unknown location should return 404
    unknown_resp = client.get("/api/locations/nonexistent/files")
    assert unknown_resp.status_code == 404


def test_remote_locations_files_endpoint_remote_error(tmp_path: Path):
    from log_view_web import create_app
    yaml_content = f"""
locations:
  - id: remote-node-error
    name: Unreachable Remote Node
    type: remote
    host: 127.0.0.1:59999
    auth_key: secret-key
    selectors:
      - ".*\\\\.log"
"""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml_content, encoding="utf-8")
    app = create_app(config_file)
    client = app.test_client()

    files_resp = client.get("/api/locations/remote-node-error/files")
    assert files_resp.status_code == 200
    assert files_resp.json["id"] == "remote-node-error"
    assert files_resp.json["files"] == []
    assert files_resp.json["error"] is not None
    assert files_resp.json["error"].startswith("Remote location error:")
