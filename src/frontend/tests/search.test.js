import assert from "node:assert/strict";
import { test } from "node:test";

import { isValidDateTime, matchingIndices, newCondition, newGroup, validationError } from "../src/search.js";

const condition = (field, operator, value, end) => ({ field, operator, value, end });
const group = (operator, ...children) => ({ operator, children });
const line = (message, overrides = {}) => ({
  number: 42,
  text: "original text with worker-1 outside the message",
  parsed: {
    date_time: "2026-12-01T04:55:01,238",
    thread: "worker-1",
    level: "ERROR",
    class_name: "example.Emailer",
    database: "Applications",
    message,
    ...overrides,
  },
});
const matches = (entry, expression) => matchingIndices([entry], expression).length === 1;

test("date-time validation accepts optional minutes, seconds, and milliseconds without calendar normalization", () => {
  for (const value of [
    "2024-02-29T23:59:59,999", "2000-02-29T00:00:00,000", "0001-01-01T00:00:00,000",
    "2024-02-29T23:59:59", "2024-02-29T23:59", "2024-02-29T23",
  ]) assert.equal(isValidDateTime(value), true, value);
  for (const value of [
    "2026-02-29T00:00:00,000", "1900-02-29T00:00:00,000", "0000-01-01T00:00:00,000",
    "2026-04-31T00:00:00,000", "2026-00-01T00:00:00,000", "2026-13-01T00:00:00,000",
    "2026-01-00T00:00:00,000", "2026-01-01T24:00:00,000", "2026-01-01T00:60:00,000",
    "2026-01-01T00:00:60,000", "2026-01-01T00:00:00.000", "2026-01-01T00:00:00,00",
    "2026-01-01T", "2026-01-01T00:00:", "2026-01-01T00:00,000", "",
  ]) assert.equal(isValidDateTime(value), false, value);
});

test("incomplete date-times represent their complete hour, minute, or second", () => {
  const entries = [
    line("start", { date_time: "2026-12-01T04:55:00,000" }),
    line("middle", { date_time: "2026-12-01T04:55:01,238" }),
    line("end", { date_time: "2026-12-01T04:55:59,999" }),
    line("next", { date_time: "2026-12-01T04:56:00,000" }),
  ];
  assert.deepEqual(matchingIndices(entries, condition("date_time", "equals", "2026-12-01T04:55")), [0, 1, 2]);
  assert.deepEqual(matchingIndices(entries, condition("date_time", "equals", "2026-12-01T04")), [0, 1, 2, 3]);
  assert.deepEqual(matchingIndices(entries, condition("date_time", "equals", "2026-12-01T04:55:01")), [1]);
  assert.deepEqual(matchingIndices(entries, condition("date_time", "after", "2026-12-01T04:55")), [0, 1, 2, 3]);
  assert.deepEqual(matchingIndices(entries, condition("date_time", "before", "2026-12-01T04:55")), [0, 1, 2]);
  assert.deepEqual(
    matchingIndices(entries, condition("date_time", "between", "2026-12-01T04:55:01", "2026-12-01T04:55")),
    [1, 2],
  );
});

test("all date operators use inclusive local timestamps and reject reversed or missing bounds", () => {
  const timestamp = "2026-12-01T04:55:01,238";
  const previous = "2026-12-01T04:55:01,237";
  const next = "2026-12-01T04:55:01,239";
  const entry = line("hello");
  for (const operator of ["equals", "after", "before", "between"]) {
    assert.equal(matches(entry, condition("date_time", operator, timestamp, timestamp)), true, operator);
  }
  for (const [operator, value, end, expected] of [
    ["equals", previous, undefined, false],
    ["after", previous, undefined, true],
    ["after", next, undefined, false],
    ["before", next, undefined, true],
    ["before", previous, undefined, false],
    ["between", previous, next, true],
    ["between", previous, previous, false],
    ["between", next, next, false],
  ]) assert.equal(matches(entry, condition("date_time", operator, value, end)), expected);
  assert.match(validationError(condition("date_time", "between", next, previous)), /start.*later/);
  assert.match(validationError(condition("date_time", "between", previous)), /valid date-time/);
  assert.match(validationError(condition("date_time", "equals", "invalid")), /valid date-time/);
  const invalidDateLine = line("hello", { date_time: "2026-02-30T00:00:00,000" });
  assert.equal(matches(invalidDateLine, condition("date_time", "before", timestamp)), false);
  assert.equal(matches(invalidDateLine, newCondition()), true);
});

test("thread and class support exact and case-sensitive literal substring matching", () => {
  const entry = line("hello");
  for (const [field, operator, value, expected] of [
    ["thread", "equals", "worker-1", true], ["thread", "equals", "worker", false],
    ["thread", "contains", "worker", true], ["thread", "contains", "Worker", false],
    ["class_name", "equals", "example.Emailer", true], ["class_name", "equals", "Emailer", false],
    ["class_name", "contains", "Emailer", true], ["class_name", "contains", "email", false],
  ]) assert.equal(matches(entry, condition(field, operator, value)), expected);
});

test("levels preserve WARN/WARNING, unknown values, and case", () => {
  for (const level of ["TRACE", "DEBUG", "INFO", "WARN", "WARNING", "ERROR", "FATAL", "CUSTOM"]) {
    const entry = line("hello", { level });
    assert.equal(matches(entry, condition("level", "equals", level)), true);
    assert.equal(matches(entry, condition("level", "equals", level.toLowerCase())), false);
  }
  assert.equal(matches(line("", { level: "WARNING" }), condition("level", "equals", "WARN")), false);
});

test("transaction ID filters match the parsed field exactly or by literal substring", () => {
  const id = "0e75bd46-f33f-489b-a7b1-ddd0a96b8ff1";
  const entry = line("request failed", { transaction_id: id });
  const blank = line("framework message", { transaction_id: "" });
  for (const [operator, value, expected] of [
    ["equals", id, true], ["equals", id.slice(0, 8), false],
    ["equals", id.toUpperCase(), false], ["equals", `txId=${id}`, false],
    ["equals", ` ${id}`, false], ["equals", `${id} `, false],
    ["contains", "f33f-489b", true], ["contains", "F33F-489B", false],
    ["contains", "*", false],
  ]) assert.equal(matches(entry, condition("transaction_id", operator, value)), expected);
  assert.equal(matches(blank, condition("transaction_id", "equals", "")), true);
  assert.equal(matches(blank, condition("transaction_id", "equals", id)), false);
  assert.equal(matches(entry, condition("transaction_id", "equals", "")), false);
  assert.equal(matches(entry, condition("transaction_id", "contains", "")), true);
  for (const absent of [
    line(`txId=${id}`),
    line(`txId=${id}`, { transaction_id: null }),
    { number: 3, text: `txId=${id}`, parsed: null },
  ]) {
    for (const operator of ["equals", "contains"]) {
      for (const value of [id, ""]) {
        assert.equal(matches(absent, condition("transaction_id", operator, value)), false);
      }
    }
  }
  assert.equal(matches(entry, condition("message", "contains", id)), false);
  assert.equal(matches(entry, condition("class_name", "contains", id)), false);
});

test("transaction filters compose with level and preserve source ordering and numbering", () => {
  const entries = [
    { ...line("start", { transaction_id: "request-1", level: "INFO" }), number: 2 },
    { ...line("failed", { transaction_id: "request-1", level: "ERROR" }), number: 9 },
    { ...line("other", { transaction_id: "request-2", level: "ERROR" }), number: 10 },
    { ...line("missing", { transaction_id: null }), number: 12 },
  ];
  const idFilter = condition("transaction_id", "equals", "request-1");
  assert.deepEqual(matchingIndices(entries, idFilter), [0, 1]);
  assert.deepEqual(matchingIndices(entries, {
    ...idFilter, children: [condition("level", "equals", "ERROR")],
  }), [1]);
  assert.deepEqual(matchingIndices(entries, group(
    "OR", idFilter, condition("transaction_id", "equals", "request-2"),
  )), [0, 1, 2]);
  assert.deepEqual(entries.map((entry) => entry.number), [2, 9, 10, 12]);
});

test("contains treats wildcards, patterns, Boolean keywords, and spaces literally", () => {
  for (const value of ["*", "?", "[a-z]", "a|b", "AND", "OR", " "]) {
    assert.equal(matches(line(`prefix${value}suffix`), condition("message", "contains", value)), true);
    assert.equal(matches(line("nomatch"), condition("message", "contains", value)), false);
  }
  assert.equal(matches(line("Timeout"), condition("message", "contains", "timeout")), false);
  assert.equal(matches(line("timeout"), condition("message", "contains", " timeout ")), false);
  assert.equal(matches(line(""), newCondition()), true);
});

test("wildcards match whole messages with explicit escaping and single-character matching", () => {
  for (const [value, message, expected] of [
    ["*timeout*", "request timeout occurred", true],
    ["Send *", "Send ", true], ["Send *", "Please Send mail", false],
    ["a?c", "abc", true], ["a?c", "ac", false], ["a?c", "abbc", false],
    ["?", "\u{1f600}", true], ["?", "ab", false],
    ["[a].", "[a].", true], ["[a].", "ab", false],
    ["\\*\\?\\\\", "*?\\", true], ["*", "", true],
    ["", "", true], ["", "anything", false], ["abc", "abc\n", false],
  ]) assert.equal(matches(line(message), condition("message", "wildcard", value)), expected, `${value}: ${message}`);
  for (const pattern of ["\\", "abc\\", "\\a", "\\."]) {
    assert.match(validationError(condition("message", "wildcard", pattern)), /Wildcard escapes/);
  }
});

test("regex searches substrings with anchors, alternation and explicit validation", () => {
  for (const [value, message, expected] of [
    ["timeout|connection refused", "request timeout occurred", true],
    ["timeout|connection refused", "connection refused", true],
    ["timeout|connection refused", "successful", false],
    ["^Send \\d+$", "Send 123", true], ["^Send \\d+$", "Please Send 123", false],
    ["timeout", "Timeout", false], ["\\*", "*", true],
  ]) assert.equal(matches(line(message), condition("message", "regex", value)), expected);
  assert.match(validationError(condition("message", "regex", "[")), /Invalid regular expression/);
  assert.match(validationError(condition("message", "regex", "")), /non-empty/);
});

test("custom fields support message operators and optional case-insensitive matching", () => {
  const entry = line("hello", { request_id: "AbC-123" });
  for (const [operator, value, expected] of [
    ["equals", "abc-123", true],
    ["contains", "C-1", true],
    ["wildcard", "abc-*", true],
    ["regex", "^abc-\\d+$", true],
  ]) {
    assert.equal(matches(entry, {
      ...condition("request_id", operator, value),
      case_sensitive: false,
    }), expected);
  }
  assert.equal(matches(entry, condition("request_id", "contains", "abc")), false);
  assert.equal(matches(entry, { ...condition("message", "equals", "HELLO"), case_sensitive: false }), true);
  assert.equal(matches(line("hello"), condition("request_id", "equals", "")), false);
});

test("message searches unparsed original text, but not other fields of parsed lines", () => {
  const unparsed = { number: 9, text: "    at worker-1 timeout", parsed: null };
  assert.equal(matches(unparsed, condition("message", "contains", "worker-1")), true);
  assert.equal(matches(line("hello"), condition("message", "contains", "worker-1")), false);
  for (const field of ["thread", "level", "class_name", "date_time"]) {
    const value = field === "date_time" ? "2026-12-01T04:55:01,238" : "";
    assert.equal(matches(unparsed, condition(field, "equals", value)), false);
  }
});

test("parsed headers own following unparsed continuation lines until the next header", () => {
  const lines = [
    { number: 1, text: "leading note", parsed: null },
    { number: 2, text: "other preamble", parsed: null },
    { ...line("request failed", { transaction_id: "request-1", level: "ERROR" }), number: 3 },
    { number: 4, text: "java.io.IOException: boom", parsed: null },
    { number: 5, text: "\tat example.Filter.run(Filter.java:60)", parsed: null },
    { ...line("request complete", { transaction_id: "request-2", level: "INFO" }), number: 6 },
    { number: 7, text: "trailing detail", parsed: null },
  ];

  assert.deepEqual(
    matchingIndices(lines, condition("transaction_id", "equals", "request-1")),
    [2, 3, 4],
  );
  assert.deepEqual(
    matchingIndices(lines, condition("level", "equals", "INFO")),
    [5, 6],
  );
  assert.deepEqual(
    matchingIndices(lines, condition("message", "contains", "IOException")),
    [2, 3, 4],
  );
  assert.deepEqual(
    matchingIndices(lines, condition("message", "contains", "request failed")),
    [2, 3, 4],
  );
  assert.deepEqual(
    matchingIndices(lines, condition("message", "wildcard", "*IOException*Filter.java*")),
    [2, 3, 4],
  );
  assert.deepEqual(
    matchingIndices(lines, condition("message", "regex", "IOException:[\\s\\S]*Filter\\.run")),
    [2, 3, 4],
  );
  assert.deepEqual(
    matchingIndices(lines, {
      ...condition("transaction_id", "equals", "request-1"),
      children: [condition("message", "contains", "Filter.java:60")],
    }),
    [2, 3, 4],
  );
  assert.deepEqual(
    matchingIndices(lines, condition("message", "contains", "leading note")),
    [0],
  );
  assert.deepEqual(
    matchingIndices(lines, condition("message", "contains", "other preamble")),
    [1],
  );
  assert.deepEqual(matchingIndices(lines, newGroup()), [0, 1, 2, 3, 4, 5, 6]);
});

test("multiline matching preserves physical objects and respects the retained boundary", () => {
  const header = Object.freeze({
    ...line("failure", { transaction_id: "request-1", level: "ERROR" }),
    number: 9998,
    parsed: Object.freeze({
      ...line("failure", { transaction_id: "request-1", level: "ERROR" }).parsed,
    }),
  });
  const continuation = Object.freeze({ number: 9999, text: "first frame", parsed: null });
  const lastBuffered = Object.freeze({ number: 10000, text: "last buffered frame", parsed: null });
  const lines = Object.freeze([header, continuation, lastBuffered]);
  const snapshot = JSON.stringify(lines);

  assert.deepEqual(
    matchingIndices(lines, condition("message", "contains", "last buffered frame")),
    [0, 1, 2],
  );
  assert.deepEqual(
    matchingIndices(lines, condition("message", "contains", "outside buffer")),
    [],
  );
  assert.equal(JSON.stringify(lines), snapshot);
  assert.equal(lines[0], header);
  assert.equal(lines[1], continuation);
});

test("nested AND/OR groups have explicit truth tables without duplicate matches", () => {
  const entries = [
    line("timeout"), line("timeout", { level: "WARN" }),
    line("timeout", { level: "INFO" }), line("success"),
  ];
  const levels = group("OR", condition("level", "equals", "ERROR"), condition("level", "equals", "WARN"));
  const expression = group("AND", levels, condition("message", "contains", "timeout"));
  assert.deepEqual(matchingIndices(entries, expression), [0, 1]);
  const either = group("OR", condition("thread", "equals", "worker-1"), condition("class_name", "contains", "Emailer"));
  assert.deepEqual(matchingIndices([
    line("", { class_name: "Other" }), line("", { thread: "worker-2" }),
    line(""), line("", { thread: "worker-2", class_name: "Other" }),
  ], either), [0, 1, 2]);
  assert.equal(matches(line(""), group("OR", group("AND"), condition("level", "equals", "INFO"))), false);
  for (const empty of [newGroup(), group("OR"), group("AND", group("OR", group("AND")))]) {
    assert.deepEqual(matchingIndices(entries, empty), [0, 1, 2, 3]);
  }
  assert.deepEqual(matchingIndices(entries, group("AND", levels)), [0, 1, 3]);
  assert.match(validationError(group("OR", newCondition(), condition("message", "regex", "["))), /Invalid/);
  assert.throws(() => matchingIndices(entries, group("OR", newCondition(), condition("message", "regex", "["))), /Invalid/);
});

test("filtering preserves source objects, metadata, numbers, and buffer boundaries", () => {
  const lines = Array.from({ length: 10000 }, (_, index) => Object.freeze({
    number: index + 1, text: index === 9999 ? "needle" : "other", parsed: null,
  }));
  const view = Object.freeze({ filename: "large.log", lines: Object.freeze(lines), total_lines: 10001, truncated: true });
  assert.deepEqual(matchingIndices(view.lines, condition("message", "contains", "needle")), [9999]);
  assert.equal(matchingIndices(view.lines, newGroup()).length, 10000);
  assert.equal(view.lines[9999].number, 10000);
  assert.equal(view.total_lines, 10001);
  assert.equal(view.truncated, true);
  assert.deepEqual(matchingIndices([], newGroup()), []);
});

test("unsupported conditions and group operators report validation errors", () => {
  assert.equal(validationError(condition("database", "equals", "Applications")), "");
  assert.match(validationError(condition("", "equals", "Applications")), /supported/);
  assert.match(validationError(condition("level", "contains", "ERR")), /supported/);
  assert.match(validationError(condition("message", "contains", null)), /text value/);
  assert.match(validationError({ ...condition("message", "contains", "x"), case_sensitive: "no" }), /enabled/);
  assert.match(validationError(group("XOR")), /AND or OR/);
});
