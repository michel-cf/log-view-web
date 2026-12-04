# Multiline Log Entries

Extends browser-local Phase 1B filtering for stack traces and other continuation
text. It does not change parsing, upload/file API contracts, buffering, line
numbers, storage, or display text.

At Phase 2 completion the retained physical-line limit is configurable
(10,000 by default). References below to 10,000 lines describe that default;
grouping always stops at the actual retained-buffer boundary. Main-file live
tails retain the latest lines, while snapshots retain the first lines.

## Entry boundaries and matching

- Within the retained 10,000-line buffer, every line matching the selected
  parser starts a log entry. Every following line with `parsed: null` belongs
  to that entry until the next parsed line or the end of the buffer.
- One or more unparsed lines before the first parsed line have no parent. Each
  remains an independent plain-text entry, preserving earlier message-search
  behavior.
- Evaluate a filter expression once per entry. Structured conditions
  (date-time, thread, level, class, transaction ID) use the parsed header.
  Message conditions use the parsed message followed by every continuation
  line, joined with `\n` in original order.
- If an entry matches, return and display every retained physical line in that
  entry. This applies whether the match came from a header field, the first-line
  message, or continuation text. Never show an orphaned stack-trace line without
  its parsed header, and never hide sibling continuation lines.
- Boolean conditions operate on the same entry. For example,
  `transaction ID = X AND message contains IOException` matches a transaction
  whose continuation contains `IOException`.
- No active filters still returns every physical line. Preserve source order,
  one-based physical line numbers, original line objects/text, counts, colors,
  and the distinction between parsed and unparsed rendering. Do not mutate API
  data or copy header fields onto continuation lines.
- Entry grouping stops at the buffer boundary. Continuations beyond line 10,000
  remain unavailable and unsearched under the existing truncation warning.
- Filtering remains cancellable in the existing worker with the same 1,000 ms
  deadline. Result counts continue to count visible physical lines, not entries.

## Compact blank transaction form

The transaction parser also accepts `LEVELtxId=<CLASS> - <MESSAGE>` as a blank
transaction ID when no whitespace exists and the value after `txId=` runs
directly into the class. Compact nonblank transaction IDs remain supported only
for canonical UUIDs, whose fixed syntax provides an unambiguous class boundary.

## Requirement mapping

| Requirement | Backend/API | Frontend | Verification |
|-------------|-------------|----------|--------------|
| Entry boundaries | No contract change; parser still emits null for continuations | Build immutable entry views inside search evaluation | Leading/trailing runs, adjacent headers, end/buffer boundary tests |
| Whole-entry filters | Existing parsed fields and physical lines | Evaluate synthetic joined message; expand matches to physical indices | Header, continuation, Boolean, wildcard/regex and no-filter tests |
| Complete display | No copied fields or renumbering | Return all member indices in source order | Viewer counts, colors, clear, worker and browser tests |
| Compact blank txId | Parser disambiguation only | Existing blank-ID display/filter | Parser/API/browser sample regression |
