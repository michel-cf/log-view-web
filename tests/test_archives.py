import gzip
from io import BytesIO
import tarfile

import pytest

from log_view_web import create_app, log_reader, routes
from log_view_web.log_reader import ArchiveError, read_log_file, read_log_path
from log_view_web.settings import FileIdentity


LINE = "2026-04-10T15:31:35,693 [worker] INFO example.Logger - \tmessage"
CONTENT = ("\ufeff" + LINE + "\r\nplain\n").encode("utf-8")


def make_tar(members):
    result = BytesIO()
    with tarfile.open(fileobj=result, mode="w") as archive:
        for name, content, kind in members:
            member = tarfile.TarInfo(name)
            member.type = kind
            member.size = len(content)
            if kind in (tarfile.SYMTYPE, tarfile.LNKTYPE):
                member.linkname = "outside.log"
            archive.addfile(member, BytesIO(content))
    return gzip.compress(result.getvalue())


@pytest.mark.parametrize("name,compress", [
    ("app.log.gz", gzip.compress),
    ("app.log.GZ", gzip.compress),
    ("app.tar.gz", lambda data: make_tar([("logs/app.log", data, tarfile.REGTYPE)])),
    ("app.tgz", lambda data: make_tar([("app.log", data, tarfile.REGTYPE)])),
])
def test_compressed_files_preserve_reader_contract(tmp_path, name, compress):
    path = tmp_path / name
    path.write_bytes(compress(CONTENT))
    view = read_log_path(path, "without_database")
    assert view.filename == str(path)
    assert view.total_lines == 2
    assert view.truncated is False
    assert [line.number for line in view.lines] == [1, 2]
    assert view.lines[0].text == LINE
    assert "database" not in view.lines[0].parsed.to_dict()
    assert view.lines[0].parsed.message == "\tmessage"
    assert view.lines[1].parsed is None
    assert list(tmp_path.iterdir()) == [path]


def test_compressed_line_limit_and_full_count():
    view = read_log_file(BytesIO(gzip.compress(b"line\n" * 10001)), "large.log.gz")
    assert view.total_lines == 10001
    assert view.truncated is True
    assert len(view.lines) == 10000


def test_tar_directories_and_empty_regular_file_are_supported():
    data = make_tar([("logs/", b"", tarfile.DIRTYPE), ("logs/empty.log", b"", tarfile.REGTYPE)])
    view = read_log_file(BytesIO(data), "empty.tar.gz")
    assert view.total_lines == 0
    assert view.lines == ()


@pytest.mark.parametrize("name,data", [
    ("broken.gz", b"not gzip"),
    ("truncated.gz", gzip.compress(CONTENT)[:-5]),
    ("bad-crc.gz", gzip.compress(CONTENT)[:-8] + b"\0" * 8),
    ("not-tar.tar.gz", gzip.compress(b"not a tar file")),
    ("truncated.tar.gz", make_tar([("app.log", CONTENT, tarfile.REGTYPE)])[:-5]),
    ("bad-crc.tar.gz", make_tar([("app.log", CONTENT, tarfile.REGTYPE)])[:-8] + b"\0" * 8),
])
def test_invalid_compressed_data_is_reported(name, data):
    with pytest.raises(ArchiveError, match="invalid, corrupt, or truncated"):
        read_log_file(BytesIO(data), name)


@pytest.mark.parametrize("members", [
    [],
    [("dir/", b"", tarfile.DIRTYPE)],
    [("a.log", b"a", tarfile.REGTYPE), ("b.log", b"b", tarfile.REGTYPE)],
    [("link.log", b"", tarfile.SYMTYPE)],
    [("link.log", b"", tarfile.LNKTYPE)],
    [("pipe", b"", tarfile.FIFOTYPE)],
    [("../outside.log", b"bad", tarfile.REGTYPE)],
    [("/absolute.log", b"bad", tarfile.REGTYPE)],
    [(r"C:\outside.log", b"bad", tarfile.REGTYPE)],
    [(r"..\outside.log", b"bad", tarfile.REGTYPE)],
])
def test_unsupported_or_unsafe_tar_members_are_rejected(members):
    with pytest.raises(ArchiveError):
        read_log_file(BytesIO(make_tar(members)), "archive.tar.gz")


@pytest.mark.parametrize("tar", [False, True])
def test_compressed_invalid_utf8_is_not_replaced(tar):
    data = make_tar([("bad.log", b"\xff", tarfile.REGTYPE)]) if tar else gzip.compress(b"\xff")
    with pytest.raises(UnicodeDecodeError):
        read_log_file(BytesIO(data), "bad.tar.gz" if tar else "bad.gz")


def test_decompression_limit_is_exact_and_includes_tar_overhead(monkeypatch):
    monkeypatch.setattr(log_reader, "MAX_DECOMPRESSED_BYTES", 1024)
    assert read_log_file(BytesIO(gzip.compress(b"a" * 1024)), "at-limit.gz").total_lines == 1
    with pytest.raises(ArchiveError, match="exceeds"):
        read_log_file(BytesIO(gzip.compress(b"a" * 1025)), "over-limit.gz")
    with pytest.raises(ArchiveError, match="exceeds"):
        read_log_file(BytesIO(make_tar([("a.log", b"a", tarfile.REGTYPE)])), "over-limit.tar.gz")


def test_tar_truncated_member_is_rejected():
    tar = gzip.decompress(make_tar([("app.log", b"x" * 20000, tarfile.REGTYPE)]))
    with pytest.raises(ArchiveError, match="truncated"):
        read_log_file(BytesIO(gzip.compress(tar[:1024])), "truncated.tar.gz")


def test_upload_compressed_and_failures_preserve_view_and_preferences():
    app = create_app()
    client = app.test_client()
    response = client.post("/api/log", data={
        "file": (BytesIO(gzip.compress(CONTENT)), "upload.log.gz"),
        "parser_format": "without_database",
    })
    assert response.status_code == 200
    assert response.json["lines"][0]["parsed"]["message"] == "\tmessage"
    previous = routes._current_view
    for data in (b"broken", gzip.compress(CONTENT)[:-4], gzip.compress(b"\xff")):
        response = client.post("/api/log", data={
            "file": (BytesIO(data), "upload.log.gz"), "parser_format": "default",
        })
        assert response.status_code == 400
        assert "error" in response.json
        assert routes._current_view is previous
    assert app.extensions["settings_store"].get_format(FileIdentity.upload("upload.log.gz")) == "without_database"
    response = client.post("/api/log", data={
        "file": (BytesIO(make_tar([("log.txt", b"archive", tarfile.REGTYPE)])), "upload.tar.gz"),
    })
    assert response.status_code == 200
    assert response.json["lines"][0]["text"] == "archive"
