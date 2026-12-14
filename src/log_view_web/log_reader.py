from dataclasses import dataclass
from collections import deque
import codecs
import gzip
from io import BufferedReader, RawIOBase, TextIOWrapper
import os
from pathlib import Path, PurePosixPath
import tarfile
from typing import BinaryIO
import zlib

from .log_parser import DEFAULT_FORMAT, ParsedLogLine, ParserFormat, parse_log_line, resolve_parser


LINE_BUFFER_SIZE = 10_000
MAX_LINE_BUFFER_SIZE = 1_000_000
MAX_DECOMPRESSED_BYTES = 256 * 1024 * 1024


class ArchiveError(ValueError):
    pass


class _StreamReader(RawIOBase):
    """Adapt read-only streams without closing the caller-owned source."""

    def __init__(self, stream: BinaryIO):
        super().__init__()
        self.stream = stream

    def readable(self) -> bool:
        return True

    def readinto(self, buffer) -> int:
        chunk = self.stream.read(len(buffer))
        buffer[:len(chunk)] = chunk
        return len(chunk)


class _LimitedReader(_StreamReader):
    def __init__(self, stream: BinaryIO):
        super().__init__(stream)
        self.remaining = MAX_DECOMPRESSED_BYTES

    def readinto(self, buffer) -> int:
        chunk = self.stream.read(min(len(buffer), self.remaining + 1))
        if len(chunk) > self.remaining:
            raise ArchiveError(
                f"Decompressed input exceeds the {MAX_DECOMPRESSED_BYTES // (1024 * 1024)} MiB limit."
            )
        buffer[:len(chunk)] = chunk
        self.remaining -= len(chunk)
        return len(chunk)


def read_log_path(
    path: Path, parser_format: str | ParserFormat = DEFAULT_FORMAT, tail: bool = False,
    line_limit: int = LINE_BUFFER_SIZE,
) -> "LogView":
    if tail:
        reader = TailReader(parser_format, line_limit)
        update = reader.read(path)
        assert update is not None
        return LogView(
            filename=str(path),
            lines=update.lines,
            truncated=update.truncated,
            total_lines=update.total_lines,
            parser_format=reader.parser.id,
            line_buffer_size=line_limit,
            parser_fields=reader.parser.fields,
        )
    with path.open("rb") as stream:
        return read_log_file(stream, str(path), parser_format=parser_format, line_limit=line_limit)


def _read_tar(
    stream: BinaryIO, filename: str, parser_format: str | ParserFormat, line_limit: int,
) -> "LogView":
    view = None
    with tarfile.open(fileobj=stream, mode="r|") as archive:
        for member in archive:
            name = member.name.replace("\\", "/")
            if (
                PurePosixPath(name).is_absolute()
                or ".." in PurePosixPath(name).parts
                or ":" in name
            ):
                raise ArchiveError("The tar archive contains an unsafe member path.")
            if member.isdir():
                continue
            if not member.isfile():
                raise ArchiveError("Tar archives cannot contain links or special files.")
            if view is not None:
                raise ArchiveError("Tar archives must contain exactly one regular log file.")
            extracted = archive.extractfile(member)
            if extracted is None:
                raise ArchiveError("The archived log file could not be read.")
            # Stream-mode tar members need a non-seekable adapter for TextIOWrapper.
            with extracted, BufferedReader(_LimitedReader(extracted)) as content:
                view = read_log(content, filename, line_limit, parser_format=parser_format)
    if view is None:
        raise ArchiveError("Tar archives must contain exactly one regular log file.")
    # Tar stops at its end marker; consume gzip's trailer to verify the checksum.
    while stream.read(64 * 1024):
        pass
    return view


def read_log_file(
    stream: BinaryIO, filename: str, *, parser_format: str | ParserFormat = DEFAULT_FORMAT,
    line_limit: int = LINE_BUFFER_SIZE,
) -> "LogView":
    lower_name = filename.lower()
    is_tar = lower_name.endswith((".tar.gz", ".tgz"))
    if not is_tar and not lower_name.endswith(".gz"):
        return read_log(stream, filename, line_limit, parser_format=parser_format)
    try:
        with gzip.GzipFile(fileobj=stream, mode="rb") as decompressed:
            with BufferedReader(_LimitedReader(decompressed)) as limited:
                if is_tar:
                    return _read_tar(limited, filename, parser_format, line_limit)
                return read_log(limited, filename, line_limit, parser_format=parser_format)
    except (gzip.BadGzipFile, EOFError, zlib.error, tarfile.TarError) as error:
        raise ArchiveError("The compressed log is invalid, corrupt, or truncated.") from error


@dataclass(frozen=True, slots=True)
class LogLine:
    number: int
    text: str
    parsed: ParsedLogLine | None

    def to_dict(self) -> dict[str, object]:
        return {
            "number": self.number,
            "text": self.text,
            "parsed": self.parsed.to_dict() if self.parsed else None,
        }


@dataclass(frozen=True, slots=True)
class LogView:
    filename: str
    lines: tuple[LogLine, ...]
    truncated: bool
    total_lines: int
    parser_format: str = DEFAULT_FORMAT
    line_buffer_size: int = LINE_BUFFER_SIZE
    parser_fields: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        return {
            "filename": self.filename,
            "lines": [line.to_dict() for line in self.lines],
            "truncated": self.truncated,
            "total_lines": self.total_lines,
            "parser_format": self.parser_format,
            "line_buffer_size": self.line_buffer_size,
            "parser_fields": list(self.parser_fields),
        }


@dataclass(frozen=True, slots=True)
class TailUpdate:
    lines: tuple[LogLine, ...]
    total_lines: int
    reset: bool
    replace_from: int
    line_buffer_size: int = LINE_BUFFER_SIZE

    @property
    def truncated(self) -> bool:
        return self.total_lines > self.line_buffer_size

    def to_dict(self) -> dict[str, object]:
        return {
            "lines": [line.to_dict() for line in self.lines],
            "total_lines": self.total_lines,
            "truncated": self.truncated,
            "reset": self.reset,
            "replace_from": self.replace_from,
        }


class TailReader:
    """Read appended bytes, retaining a bounded tail and any unfinished UTF-8 line."""

    def __init__(
        self, parser_format: str | ParserFormat = DEFAULT_FORMAT,
        line_limit: int = LINE_BUFFER_SIZE,
    ):
        self.parser = resolve_parser(parser_format)
        self.line_limit = validate_line_buffer_size(line_limit)
        self.identity: tuple[int, int] | None = None
        self._reset()

    def _reset(self) -> None:
        self.offset = 0
        self.anchor = b""
        self.modified = 0
        self.completed = 0
        self.partial = ""
        self.lines: deque[LogLine] = deque(maxlen=self.line_limit)
        self.decoder = codecs.getincrementaldecoder("utf-8-sig")()
        self.pending_cr = False

    def _line(self, number: int, text: str) -> LogLine:
        return LogLine(number, text, parse_log_line(text, self.parser))

    def read(self, path: Path) -> TailUpdate | None:
        with path.open("rb") as stream:
            metadata = os.fstat(stream.fileno())
            identity = (metadata.st_dev, metadata.st_ino)
            reset = identity != self.identity or metadata.st_size < self.offset
            if not reset and self.offset:
                # Detect copy/truncate/rewrite even if the file regrew between checks.
                stream.seek(self.offset - len(self.anchor))
                reset = stream.read(len(self.anchor)) != self.anchor
                reset |= metadata.st_size == self.offset and metadata.st_mtime_ns != self.modified
            if reset:
                self._reset()
                self.identity = identity
            replace_from = self.completed + 1
            changed = reset
            stream.seek(self.offset)
            # A finite snapshot prevents a busy writer from monopolizing this reader.
            remaining = metadata.st_size - self.offset
            while remaining > 0:
                chunk = stream.read(min(remaining, 64 * 1024))
                if not chunk:
                    break
                remaining -= len(chunk)
                self.offset += len(chunk)
                self.anchor = (self.anchor + chunk)[-128:]
                text = self.decoder.decode(chunk, final=False)
                if text:
                    skip_lf = self.pending_cr and text.startswith("\n")
                    self.pending_cr = text.endswith("\r")
                    # Count a trailing CR immediately, but consume a later LF only once.
                    text = text[1:] if skip_lf else text
                    text = text.replace("\r\n", "\n").replace("\r", "\n")
                changed |= bool(text)
                parts = (self.partial + text).split("\n")
                for part in parts[:-1]:
                    self.completed += 1
                    self.lines.append(self._line(self.completed, part))
                self.partial = parts[-1]
            self.modified = metadata.st_mtime_ns
        if not changed:
            return None
        lines = list(self.lines)
        if self.partial:
            lines.append(self._line(self.completed + 1, self.partial))
        total = self.completed + bool(self.partial)
        return TailUpdate(
            tuple(line for line in lines[-self.line_limit:] if reset or line.number >= replace_from),
            total, reset, 1 if reset else replace_from, self.line_limit,
        )


def validate_line_buffer_size(value: object) -> int:
    if (
        not isinstance(value, int)
        or isinstance(value, bool)
        or not 1 <= value <= MAX_LINE_BUFFER_SIZE
    ):
        raise ValueError(
            f"Line buffer size must be an integer from 1 to {MAX_LINE_BUFFER_SIZE:,}."
        )
    return value


def read_log(
    stream: BinaryIO,
    filename: str,
    line_limit: int = LINE_BUFFER_SIZE,
    *,
    parser_format: str | ParserFormat = DEFAULT_FORMAT,
) -> LogView:
    line_limit = validate_line_buffer_size(line_limit)
    parser = resolve_parser(parser_format)
    buffered_lines: list[LogLine] = []
    total_lines = 0

    with TextIOWrapper(
        BufferedReader(_StreamReader(stream)), encoding="utf-8-sig", newline=None,
    ) as text_stream:
        for total_lines, text in enumerate(text_stream, start=1):
            if total_lines <= line_limit:
                line_text = text.rstrip("\r\n")
                buffered_lines.append(
                    LogLine(
                        number=total_lines,
                        text=line_text,
                        parsed=parse_log_line(line_text, parser),
                    )
                )
    return LogView(
        filename=filename,
        lines=tuple(buffered_lines),
        truncated=total_lines > line_limit,
        total_lines=total_lines,
        parser_format=parser.id,
        line_buffer_size=line_limit,
        parser_fields=parser.fields,
    )


def read_remote_log(
    location: object,
    filename: str,
    *,
    parser_format: str | ParserFormat = DEFAULT_FORMAT,
    line_limit: int = LINE_BUFFER_SIZE,
    tail: bool = False,
) -> LogView:
    from .config import LogLocation
    from .remote_client import fetch_remote_snapshot

    assert isinstance(location, LogLocation)
    line_limit = validate_line_buffer_size(line_limit)
    parser = resolve_parser(parser_format)
    raw_lines, truncated, total_lines = fetch_remote_snapshot(
        location, filename, line_limit=line_limit, tail=tail,
    )
    start_num = (total_lines - len(raw_lines) + 1) if (tail and truncated) else 1
    if start_num < 1:
        start_num = 1
    buffered_lines = [
        LogLine(
            number=idx,
            text=line,
            parsed=parse_log_line(line, parser),
        )
        for idx, line in enumerate(raw_lines, start=start_num)
    ]
    return LogView(
        filename=filename,
        lines=tuple(buffered_lines),
        truncated=truncated,
        total_lines=total_lines,
        parser_format=parser.id,
        line_buffer_size=line_limit,
        parser_fields=parser.fields,
    )
