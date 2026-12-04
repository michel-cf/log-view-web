# Phase 1A Specification: Basic Log Parsing and Highlighting

## 1. Purpose

Phase 1A extends the Phase 1 viewer with a hardcoded proof-of-concept parser for
one common plain-text log layout. Parsed fields are displayed as distinct
segments, and recognized log levels receive colors that make severity easier to
scan.

This phase does not introduce configurable formats, filtering, search, or
structured-log support. Lines that do not match the known layout remain visible
as unchanged plain text.

## 2. Supported format

The parser recognizes complete lines with this shape:

```text
<DATE_TIME> [<THREAD>] <LOG_LEVEL> <CLASS> (<DATABASE>) - <MESSAGE>
```

Example:

```text
2026-12-01T04:55:01,238 [http-nio-8080-exec-38] INFO  be.graco.portal.service.dao.emailer.EmailerDaoImpl (Applications) - Send message
```

Parsed fields:

- `date_time`: `2026-12-01T04:55:01,238`
- `thread`: `http-nio-8080-exec-38`
- `level`: `INFO`
- `class_name`: `be.graco.portal.service.dao.emailer.EmailerDaoImpl`
- `database`: `Applications`
- `message`: `Send message`

The accepted date-time shape is `YYYY-MM-DDTHH:MM:SS,mmm`. Thread and database
values must be enclosed in brackets and parentheses respectively. The class is
the non-whitespace value between the level and database. The message may be
empty and may contain any remaining text.

## 3. Backend requirements

- Parsing shall occur while buffered lines are created.
- Each line shall continue to include its one-based `number` and original
  `text`.
- A matching line shall also include a `parsed` object with `date_time`,
  `thread`, `level`, `class_name`, `database`, and `message`.
- An unmatched line shall include `parsed` as `null`.
- Parsing shall not change the 10,000-line buffer, UTF-8 behavior, file
  replacement behavior, or total line count.
- The parser shall be isolated from file reading so additional hardcoded
  formats can be added deliberately in later work.

## 4. Frontend requirements

- Matching lines shall render their parsed fields in source order.
- Log levels shall be visually distinct using fixed colors:
  - `TRACE`: muted gray
  - `DEBUG`: blue
  - `INFO`: green
  - `WARN` and `WARNING`: amber
  - `ERROR` and `FATAL`: red
- Unknown parsed levels shall use the normal foreground color.
- Date-time, thread, class, database, and message shall remain readable in the
  existing monospace output.
- Unmatched lines, including stack-trace continuation lines, shall render their
  original text without loss or reformatting.
- Long parsed and unparsed lines shall retain horizontal scrolling.

## 5. Out of scope

- User-defined or configuration-driven log formats.
- Multiple selectable parser profiles.
- Timestamp conversion, level normalization, stack-trace grouping, or semantic
  interpretation of any field.
- Search, filtering, sorting, hiding, or highlighting arbitrary text.
- JSON, XML, or other structured log formats.

## 6. API example

```json
{
  "number": 1,
  "text": "2026-12-01T04:55:01,238 [http-nio-8080-exec-38] INFO  be.graco.portal.service.dao.emailer.EmailerDaoImpl (Applications) - Send message",
  "parsed": {
    "date_time": "2026-12-01T04:55:01,238",
    "thread": "http-nio-8080-exec-38",
    "level": "INFO",
    "class_name": "be.graco.portal.service.dao.emailer.EmailerDaoImpl",
    "database": "Applications",
    "message": "Send message"
  }
}
```

## 7. Acceptance criteria

- The example line is split into the six documented fields.
- Recognized levels are color-coded in the browser.
- Unmatched lines are displayed unchanged.
- Mixed parsed lines and stack-trace lines preserve source order and line
  numbers.
- Empty files and files exceeding 10,000 lines retain Phase 1 behavior.
- Backend tests and the production frontend build pass on Windows.

