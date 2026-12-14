import gzip
from io import BytesIO

import pytest
import yaml

from log_view_web import create_app
from log_view_web.log_parser import parse_log_line
from log_view_web.log_reader import read_log


TRANSACTION_ID = "0e75bd46-f33f-489b-a7b1-ddd0a96b8ff1"
CLASS_NAME = "com.graco.serp.rest.RestRequestLoggingFilter"
START_MESSAGE = (
    "REST request start: method=GET, uri=/rest/pricing, "
    "remoteAddr=127.0.0.1, forwardedFor=null"
)
ERROR_MESSAGE = (
    "REST request failed: method=GET, uri=/rest/pricing, elapsedMs=37, "
    "remoteAddr=127.0.0.1, forwardedFor=null, message=boom"
)
START_LINE = f"2026-05-29T11:07:53,483 [main] INFO  txId={TRANSACTION_ID} {CLASS_NAME} - {START_MESSAGE}"
ERROR_LINE = f"2026-05-29T11:07:53,497 [main] ERROR txId={TRANSACTION_ID} {CLASS_NAME} - {ERROR_MESSAGE}"
COMPACT_LINE = (
    f"2026-05-29T11:10:36,870 [main] INFOtxId={TRANSACTION_ID}{CLASS_NAME} "
    "- REST request end: status=200"
)
BLANK_LINE = (
    "2026-05-29T11:11:04,244 [main] INFO  txId= "
    "org.springframework.test.context.support.DefaultTestContextBootstrapper "
    "- Loaded default TestExecutionListener class names"
)
COMPACT_BLANK_LINE = (
    "2026-05-29T11:11:04,251 [main] "
    "INFOtxId=org.springframework.test.context.support.DefaultTestContextBootstrapper "
    "- Using TestExecutionListeners"
)


@pytest.mark.parametrize("text,level,date_time,message", [
    (START_LINE, "INFO", "2026-05-29T11:07:53,483", START_MESSAGE),
    (ERROR_LINE, "ERROR", "2026-05-29T11:07:53,497", ERROR_MESSAGE),
])
def test_parses_transaction_samples(text, level, date_time, message):
    parsed = parse_log_line(text, "with_transaction_id")
    assert parsed is not None
    assert parsed.to_dict() == {
        "date_time": date_time,
        "thread": "main",
        "level": level,
        "class_name": CLASS_NAME,
        "transaction_id": TRANSACTION_ID,
        "message": message,
    }
    assert parse_log_line(text) is None
    assert parse_log_line(text, "without_database") is None


@pytest.mark.parametrize("transaction_id", ["ABC-123", "request_42", TRANSACTION_ID])
@pytest.mark.parametrize("message", ["", "\tat example.Logger.run(Logger.java:1)", "  spaced txId=other - text"])
def test_transaction_values_are_preserved(transaction_id, message):
    text = f"2026-05-29T11:07:53,483 [main] INFO txId={transaction_id} example.Logger - {message}"
    parsed = parse_log_line(text, "with_transaction_id")
    assert parsed.to_dict()["transaction_id"] == transaction_id
    assert parsed.message == message


def test_parses_compact_uuid_and_class_without_separating_whitespace():
    parsed = parse_log_line(COMPACT_LINE, "with_transaction_id")
    assert parsed is not None
    assert parsed.level == "INFO"
    assert parsed.to_dict()["transaction_id"] == TRANSACTION_ID
    assert parsed.to_dict()["class_name"] == CLASS_NAME
    assert parsed.message == "REST request end: status=200"
    assert "database" not in parsed.to_dict()


def test_parses_blank_transaction_id_as_empty_string():
    for text, message in [
        (BLANK_LINE, "Loaded default TestExecutionListener class names"),
        (COMPACT_BLANK_LINE, "Using TestExecutionListeners"),
    ]:
        parsed = parse_log_line(text, "with_transaction_id")
        assert parsed is not None
        assert parsed.to_dict()["transaction_id"] == ""
        assert parsed.to_dict()["class_name"] == (
            "org.springframework.test.context.support.DefaultTestContextBootstrapper"
        )
        assert parsed.message == message


@pytest.mark.parametrize("text", [
    f"2026-05-29T11:07:53,483 [main] INFO {CLASS_NAME} - txId={TRANSACTION_ID}",
    f"2026-05-29T11:07:53,483 [main] INFO txId=abc def {CLASS_NAME} - message",
    f"2026-05-29T11:07:53,483 [main] INFO txID={TRANSACTION_ID} {CLASS_NAME} - message",
    f"2026-05-29T11:07:53,483 [main] INFO txId={TRANSACTION_ID} {CLASS_NAME} (db) - message",
    "    at example.Logger.run(Logger.java:1)",
])
def test_transaction_format_rejects_malformed_fields(text):
    assert parse_log_line(text, "with_transaction_id") is None


@pytest.mark.parametrize("parser_format,suffix", [
    ("default", "(db) - message txId=abc"),
    ("without_database", "- message txId=abc"),
])
def test_existing_formats_do_not_add_transaction_id(parser_format, suffix):
    parsed = parse_log_line(
        f"2026-05-29T11:07:53,483 [main] INFO {CLASS_NAME} {suffix}", parser_format,
    )
    assert "transaction_id" not in parsed.to_dict()
    assert parsed.message == "message txId=abc"


def test_reader_preserves_transaction_text_bom_and_buffer_contract():
    content = f"\ufeff{START_LINE}\r\n{ERROR_LINE}\r\nunmatched\n"
    view = read_log(BytesIO(content.encode()), "transactions.log", line_limit=2,
                    parser_format="with_transaction_id")
    assert view.total_lines == 3
    assert view.truncated is True
    assert [line.number for line in view.lines] == [1, 2]
    assert [line.text for line in view.lines] == [START_LINE, ERROR_LINE]
    assert all(line.parsed.to_dict()["transaction_id"] == TRANSACTION_ID for line in view.lines)


def test_upload_transaction_format_persists_after_restart():
    content = f"{START_LINE}\n{ERROR_LINE}\nstack trace".encode()
    client = create_app().test_client()
    response = client.post("/api/log", data={
        "file": (BytesIO(content), "transactions.log"), "parser_format": "with_transaction_id",
    })
    assert response.status_code == 200
    assert response.json["parser_format"] == "with_transaction_id"
    assert response.json["lines"][0]["parsed"]["transaction_id"] == TRANSACTION_ID
    assert response.json["lines"][1]["parsed"]["class_name"] == CLASS_NAME
    assert response.json["lines"][2]["parsed"] is None
    restarted = create_app().test_client()
    restored = restarted.post("/api/log", data={"file": (BytesIO(content), "transactions.log")})
    assert restored.json == response.json


def test_server_transaction_format_inherits_to_compressed_rolls(tmp_path):
    (tmp_path / "transactions.log").write_text(START_LINE, encoding="utf-8")
    (tmp_path / "transactions.log.1.gz").write_bytes(gzip.compress(ERROR_LINE.encode()))
    config = tmp_path / "locations.yaml"
    config.write_text(yaml.safe_dump({"locations": [{
        "id": "transactions", "base_path": ".", "selectors": [r".*\.log"],
        "rolled_files": [{"pattern": r"(?P<base>.+\.log)\.\d+\.gz", "log_file": r"\g<base>"}],
    }]}), encoding="utf-8")
    client = create_app(config).test_client()
    endpoint = "/api/locations/transactions/log"
    response = client.post(endpoint, json={
        "filename": "transactions.log", "parser_format": "with_transaction_id",
    })
    assert response.status_code == 200
    assert response.json["lines"][0]["parsed"]["transaction_id"] == TRANSACTION_ID
    restarted = create_app(config).test_client()
    rolled = restarted.post(endpoint, json={"filename": "transactions.log.1.gz"})
    assert rolled.status_code == 200
    assert rolled.json["parser_format"] == "with_transaction_id"
    assert rolled.json["lines"][0]["parsed"]["transaction_id"] == TRANSACTION_ID
    assert rolled.json["lines"][0]["parsed"]["level"] == "ERROR"
