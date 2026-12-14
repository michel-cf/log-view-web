from io import BytesIO
from tempfile import SpooledTemporaryFile

import pytest

from log_view_web.log_reader import read_log


def test_reads_stream_without_io_capability_methods():
    source = BytesIO("\ufeffcaf\u00e9\r\nsecond\rthird\n".encode("utf-8"))

    class ReadOnlyStream:
        def read(self, size):
            assert size > 0
            return source.read(min(size, 2))

    view = read_log(ReadOnlyStream(), "upload.log", line_limit=2)

    assert [line.text for line in view.lines] == ["caf\u00e9", "second"]
    assert [line.number for line in view.lines] == [1, 2]
    assert view.total_lines == 3
    assert view.truncated is True
    assert not source.closed


@pytest.mark.parametrize("rolled", [False, True])
@pytest.mark.parametrize("content", [b"\xef\xbb\xbffirst\r\nsecond\n", b"\xff"])
def test_spooled_upload_preserves_stream_ownership(rolled, content):
    with SpooledTemporaryFile(mode="w+b") as stream:
        stream.write(content)
        if rolled:
            stream.rollover()
        stream.seek(0)

        if content == b"\xff":
            with pytest.raises(UnicodeDecodeError):
                read_log(stream, "upload.log")
        else:
            view = read_log(stream, "upload.log")
            assert [line.text for line in view.lines] == ["first", "second"]

        assert not stream.closed
        stream.seek(0)
        assert stream.read() == content


def test_reads_utf8_bom_and_preserves_line_numbers():
    view = read_log(BytesIO(b"\xef\xbb\xbffirst\r\nsecond\n"), "app.log")

    assert view.filename == "app.log"
    assert [line.number for line in view.lines] == [1, 2]
    assert [line.text for line in view.lines] == ["first", "second"]
    assert [line.parsed for line in view.lines] == [None, None]
    assert view.total_lines == 2
    assert view.truncated is False


def test_empty_file_has_no_lines():
    view = read_log(BytesIO(b""), "empty.log")

    assert view.lines == ()
    assert view.total_lines == 0
    assert view.truncated is False


def test_counts_all_lines_but_only_buffers_up_to_limit():
    view = read_log(BytesIO(b"one\ntwo\nthree\n"), "large.log", line_limit=2)

    assert [line.text for line in view.lines] == ["one", "two"]
    assert view.total_lines == 3
    assert view.truncated is True


def test_parses_matching_lines_while_preserving_original_text():
    text = (
        "2026-12-01T04:55:01,238 [worker-1] ERROR "
        "example.Service (Main) - Failed"
    )

    view = read_log(BytesIO(text.encode()), "application.log")

    assert view.lines[0].text == text
    assert view.lines[0].parsed is not None
    assert view.lines[0].parsed.level == "ERROR"


def test_alternative_parser_preserves_bom_buffer_and_line_counts():
    text = "2026-04-10T15:31:35,693 [worker] INFO example.Logger - \tmessage"
    data = ("\ufeff" + text + "\r\nunmatched\noutside\n").encode("utf-8")
    view = read_log(BytesIO(data), "app.log", line_limit=2, parser_format="without_database")
    assert view.parser_format == "without_database"
    assert view.total_lines == 3
    assert view.truncated is True
    assert [line.number for line in view.lines] == [1, 2]
    assert view.lines[0].text == text
    assert "database" not in view.lines[0].parsed.to_dict()
    assert view.lines[0].parsed.message == "\tmessage"
    assert view.lines[1].parsed is None
