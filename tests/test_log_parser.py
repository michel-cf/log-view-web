import pytest

from log_view_web.log_parser import ParsedLogLine, parse_log_line


def test_parses_supported_log_line():
    text = (
        "2026-12-01T04:55:01,238 [http-nio-8080-exec-38] INFO  "
        "be.graco.portal.service.dao.emailer.EmailerDaoImpl "
        "(Applications) - Send message"
    )

    assert parse_log_line(text) == ParsedLogLine(
        date_time="2026-12-01T04:55:01,238",
        level="INFO",
        message="Send message",
        fields={
            "thread": "http-nio-8080-exec-38",
            "class_name": "be.graco.portal.service.dao.emailer.EmailerDaoImpl",
            "database": "Applications",
        },
    )


def test_allows_empty_message():
    text = (
        "2026-12-01T04:55:01,239 [http-nio-8080-exec-38] INFO "
        "example.Logger (Applications) - "
    )

    parsed = parse_log_line(text)

    assert parsed is not None
    assert parsed.message == ""


def test_returns_none_for_stack_trace_line():
    assert parse_log_line("    at example.Service.run(Service.java:42)") is None


def test_returns_none_for_other_timestamp_format():
    text = (
        "01-Dec-2026 04:59:15.446 SEVERE [http-nio-8080-exec-10] "
        "org.apache.catalina.core.StandardWrapperValve.invoke() - failed"
    )

    assert parse_log_line(text) is None


@pytest.mark.parametrize("level,class_name,message", [
    ("INFO ", "example.jobs.RefreshJob.SysOut", "Test Email Addresses: test@example.invalid"),
    ("INFO ", "example.jobs.RefreshJob.SysOut", "Generated placeholder value: [redacted]"),
    ("INFO ", "example.workers.RefreshWorker", "Found config for country: DE (options: false)"),
    ("INFO ", "example.workers.RefreshWorker", "Found region parser for country: DE"),
    ("ERROR", "example.jobs.RefreshJob.SysErr", "java.lang.ExceptionInInitializerError"),
    ("ERROR", "example.jobs.RefreshJob.SysErr", "\tat example.Helper.<clinit>(Helper.java:82)"),
])
def test_alternative_format_preserves_sample_structure(level, class_name, message):
    text = f"2026-04-10T15:31:35,693 [obsidian-job-runner-1] {level} {class_name} - {message}"
    assert parse_log_line(text) is None
    assert parse_log_line(text, "without_database") == ParsedLogLine(
        date_time="2026-04-10T15:31:35,693",
        level=level.strip(),
        message=message,
        fields={"thread": "obsidian-job-runner-1", "class_name": class_name},
    )


def test_formats_are_explicit_and_default_empty_database_is_preserved():
    text = "2026-04-10T15:31:35,693 [worker] INFO example.Logger () - message"
    assert parse_log_line(text).to_dict()["database"] == ""
    assert parse_log_line(text, "without_database") is None
    assert parse_log_line("    at example.Logger.run(Logger.java:1)", "without_database") is None
    assert parse_log_line("invalid timestamp [worker] INFO example.Logger - message", "without_database") is None


@pytest.mark.parametrize("message", ["", "\tindented", "   spaced", "message - suffix (db)", "<script>x</script>"])
def test_alternative_message_is_not_trimmed(message):
    text = f"2026-04-10T15:31:35,693 [worker] INFO example.Logger - {message}"
    assert parse_log_line(text, "without_database").message == message


def test_unknown_parser_is_not_silently_defaulted():
    with pytest.raises(ValueError, match="supported parser"):
        parse_log_line("plain", "unknown")
