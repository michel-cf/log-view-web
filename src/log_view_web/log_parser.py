from dataclasses import dataclass
from datetime import datetime, timezone
from re import error as PatternError

import regex as re


DEFAULT_FORMAT = "default"
DEFAULT_TIMESTAMP_FORMAT = "%Y-%m-%dT%H:%M:%S,%f"
BASE_FIELDS = ("date_time", "level", "message")
_INTERNAL_FIELDS = {
    "attached_transaction_id", "attached_class_name", "blank_attached_class_name",
}

_LINE_START = (
    r"^(?P<date_time>\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2},\d{3}) "
    r"\[(?P<thread>[^\]]+)\]\s+"
)
_LINE_HEADER = _LINE_START + r"(?P<level>[A-Z]+)\s+"
_LINE_PREFIX = _LINE_HEADER + r"(?P<class_name>\S+)\s+"

LOG_LINE_PATTERN = re.compile(
    _LINE_PREFIX + r"\((?P<database>[^)]*)\)\s+-\s?(?P<message>.*)$"
)
WITHOUT_DATABASE_PATTERN = re.compile(
    _LINE_PREFIX + r"- ?(?P<message>.*)$"
)
WITH_TRANSACTION_ID_PATTERN = re.compile(
    _LINE_START + r"(?P<level>[A-Z]+)\s*txId=(?:"
    r"(?P<attached_transaction_id>[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-"
    r"[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12})"
    r"(?P<attached_class_name>\S+)"
    r"|(?P<blank_attached_class_name>\S+)"
    r"|(?P<transaction_id>\S*)\s+(?P<class_name>\S+)"
    r")\s+- ?(?P<message>.*)$"
)
SIMPLE_TIMESTAMP_PATTERN = re.compile(
    r"^\d{4}(?P<date_separator>[-/])\d{2}(?P=date_separator)\d{2}"
    r"(?P<date_time_separator>[T ])\d{2}:\d{2}:\d{2}(?P<milliseconds>,\d{3})?$"
)


@dataclass(frozen=True, slots=True)
class ParserFormat:
    id: str
    name: str
    pattern: re.Pattern[str]
    timestamp_format: str = ""

    @property
    def fields(self) -> tuple[str, ...]:
        excluded = _INTERNAL_FIELDS if _uses_legacy_transaction_groups(self) else set()
        custom = (
            name for name in self.pattern.groupindex
            if name not in set(BASE_FIELDS) | excluded
        )
        return (*BASE_FIELDS, *custom)

    def to_dict(self) -> dict[str, str]:
        return {
            "id": self.id,
            "name": self.name,
            "pattern": self.pattern.pattern,
            "timestamp_format": self.timestamp_format,
        }


PARSER_FORMATS = (
    ParserFormat(
        DEFAULT_FORMAT, "Default (with database)", LOG_LINE_PATTERN, DEFAULT_TIMESTAMP_FORMAT,
    ),
    ParserFormat(
        "without_database", "Without database", WITHOUT_DATABASE_PATTERN, DEFAULT_TIMESTAMP_FORMAT,
    ),
    ParserFormat(
        "with_transaction_id", "With transaction ID",
        WITH_TRANSACTION_ID_PATTERN, DEFAULT_TIMESTAMP_FORMAT,
    ),
)


def validate_parser_format(value: object) -> str:
    if not isinstance(value, str) or not any(item.id == value for item in PARSER_FORMATS):
        raise ValueError("Select a supported parser format.")
    return value


def parser_definition(value: object, format_id: str) -> ParserFormat:
    if not isinstance(value, dict) or set(value) != {"name", "pattern", "timestamp_format"}:
        raise ValueError("Provide a name, pattern, and timestamp_format.")
    name, pattern, timestamp_format = (value[key] for key in ("name", "pattern", "timestamp_format"))
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 100:
        raise ValueError("Enter a parser name of 1 to 100 characters.")
    if not isinstance(pattern, str) or not pattern or len(pattern) > 10_000:
        raise ValueError("Enter a regular expression of 1 to 10,000 characters.")
    if not isinstance(timestamp_format, str) or len(timestamp_format) > 200:
        raise ValueError("Timestamp format must be text of at most 200 characters.")
    try:
        compiled = re.compile(pattern)
    except RecursionError as error:
        raise ValueError("The parser regular expression is too deeply nested. Simplify the pattern.") from error
    except re.error as error:
        raise ValueError(f"Invalid parser regular expression: {error}") from error
    if "message" not in compiled.groupindex:
        raise ValueError("The pattern must include a named message group: (?P<message>...).")
    if timestamp_format:
        if "date_time" not in compiled.groupindex:
            raise ValueError("A timestamp format requires a named date_time group.")
        # Validate directives without depending on the current file matching the pattern.
        try:
            sample = datetime(2026, 5, 27, 13, 12, 4, 14000, tzinfo=timezone.utc).strftime(timestamp_format)
            datetime.strptime(sample, timestamp_format)
        except (ValueError, PatternError) as error:
            raise ValueError(f"Invalid timestamp format: {error}") from error
    return ParserFormat(format_id, name.strip(), compiled, timestamp_format)


def resolve_parser(parser_format: str | ParserFormat) -> ParserFormat:
    if isinstance(parser_format, ParserFormat):
        return parser_format
    validate_parser_format(parser_format)
    return next(item for item in PARSER_FORMATS if item.id == parser_format)


@dataclass(frozen=True, slots=True)
class ParsedLogLine:
    date_time: str
    level: str
    message: str
    fields: dict[str, str | None]

    def to_dict(self) -> dict[str, str | None]:
        return {
            "date_time": self.date_time,
            "level": self.level,
            "message": self.message,
            **self.fields,
        }


def _uses_legacy_transaction_groups(parser: ParserFormat) -> bool:
    groups = set(parser.pattern.groupindex)
    return (
        parser.id == "with_transaction_id"
        and _INTERNAL_FIELDS <= groups
        and {"thread", "transaction_id", "class_name"} <= groups
    )


def parse_log_line(
    text: str, parser_format: str | ParserFormat = DEFAULT_FORMAT,
) -> ParsedLogLine | None:
    parsed, _, _ = parse_log_line_with_diagnostic(text, parser_format)
    return parsed


def parse_log_line_with_diagnostic(
    text: str, parser_format: str | ParserFormat = DEFAULT_FORMAT,
) -> tuple[ParsedLogLine | None, str | None, str | None]:
    parser = resolve_parser(parser_format)
    try:
        match = parser.pattern.fullmatch(text, timeout=0.05)
    except TimeoutError as error:
        raise ValueError("Parser matching exceeded the 50 ms per-line limit. Simplify the pattern.") from error
    if match is None:
        return None, None, None
    fields = match.groupdict()
    if fields.get("message") is None:
        return None, None, None
    date_time = fields.get("date_time") or ""
    suggested_timestamp_format = suggest_timestamp_format(date_time)
    if parser.timestamp_format and date_time:
        try:
            timestamp = datetime.strptime(date_time, parser.timestamp_format)
        except ValueError:
            return (
                None,
                f'The line regular expression matched, but timestamp "{date_time}" '
                f'does not match Timestamp format "{parser.timestamp_format}".',
                suggested_timestamp_format,
            )
        date_time = (
            f"{timestamp.year:04d}-{timestamp.month:02d}-{timestamp.day:02d}"
            f"T{timestamp.hour:02d}:{timestamp.minute:02d}:{timestamp.second:02d},"
            f"{timestamp.microsecond // 1000:03d}"
        )
    custom_fields = {
        name: value for name, value in fields.items() if name not in BASE_FIELDS
    }
    if _uses_legacy_transaction_groups(parser):
        custom_fields["class_name"] = (
            fields.get("class_name")
            or fields.get("attached_class_name")
            or fields.get("blank_attached_class_name")
            or ""
        )
        custom_fields["transaction_id"] = (
            fields["attached_transaction_id"]
            if fields.get("attached_transaction_id") is not None
            else "" if fields.get("blank_attached_class_name") is not None
            else fields.get("transaction_id")
        )
        for name in _INTERNAL_FIELDS:
            custom_fields.pop(name, None)
    return (
        ParsedLogLine(
            date_time=date_time,
            level=fields.get("level") or "",
            message=fields["message"],
            fields=custom_fields,
        ),
        None,
        suggested_timestamp_format if not parser.timestamp_format else None,
    )


def suggest_timestamp_format(value: str) -> str | None:
    match = SIMPLE_TIMESTAMP_PATTERN.fullmatch(value)
    if match is None:
        return None
    date_separator = match.group("date_separator")
    date_time_separator = match.group("date_time_separator")
    milliseconds = ",%f" if match.group("milliseconds") else ""
    return (
        f"%Y{date_separator}%m{date_separator}%d"
        f"{date_time_separator}%H:%M:%S{milliseconds}"
    )
