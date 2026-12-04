# Phase 1B Specification: Basic Filtering and Search

**Status:** Complete

## 1. Purpose

Phase 1B extends the Phase 1A viewer with filters for date-time, thread, log
level, class, and message text. Users arrange search constructs in a compact tree where sibling filters are
`OR` alternatives and child filters are `AND` constraints.

Filtering operates only on the current in-memory buffer. This phase does not
add configuration, persistence, full-file searching, or new log formats.

## 2. Search scope and invariants

- Search only the first 10,000 retained lines, not the rest of a truncated file.
- Preserve the original uploaded data, source order, one-based line numbers,
  parsed fields, level colors, and plain-text rendering of unmatched lines.
- Filtering must not change `total_lines` or the upload's `truncated` flag.
- Clearing all filters restores the complete retained view without an upload.
- A successful new upload replaces the view and clears its filters and results.
  A failed upload must not apply results from another file.
- Preserve UTF-8/BOM support and the existing hardcoded Phase 1A parser.
- Search terms and log contents are data, never executable code or HTML.

## 3. Filter constructs

Each condition selects a field, an operator, and the required value or values.
All text matching is case-sensitive in this phase. Values are not implicitly
trimmed, so spaces can be searched literally.

| UI field | Parsed field | Supported operators |
|----------|--------------|---------------------|
| Date-time | `date_time` | Equals, on or after, on or before, between |
| Thread | `thread` | Equals, contains |
| Log level | `level` | Equals |
| Class | `class_name` | Equals, contains |
| Message | `message` | Contains, wildcard, regular expression |

### Date-time

- Accept valid local date-times as `YYYY-MM-DDTHH`, with optional minutes,
  seconds, and milliseconds. An incomplete value represents that entire hour,
  minute, or second; the full log timestamp remains
  `YYYY-MM-DDTHH:MM:SS,mmm`.
- Do not infer a timezone or convert timestamps.
- Equality matches the complete represented interval. Range boundaries are
  inclusive; an incomplete start uses the interval start and an incomplete end
  uses the interval end.
- `Between` requires both bounds and rejects a start later than its end.
  One-sided ranges use `on or after` or `on or before`.
- Reject impossible query dates rather than normalizing them silently.
- A parsed timestamp with an impossible calendar date does not match date-time
  conditions. The line remains eligible for other conditions and stays intact.

### Thread, level, and class

- Equality matches the entire field; contains matches a literal substring.
- Class matching uses the complete class name, including its package.
- Level matching uses the parsed value without normalization. `WARN` and
  `WARNING` are distinct and can be combined with `OR`.
- Allow unknown parsed levels as well as standard levels.

### Message text, wildcards, and patterns

- Contains treats every character literally, including `*`, `?`, and regex
  metacharacters.
- Wildcard matches the entire message: `*` matches zero or more characters and
  `?` matches exactly one character. For example, `*timeout*` finds a substring,
  while `Send *` matches messages beginning with `Send `.
- In wildcard mode, `\*`, `\?`, and `\\` match literal `*`, `?`, and `\`.
  A trailing backslash or any other escape is a validation error. Other
  characters, including brackets and dots, are literal.
- Regular expression uses JavaScript regex syntax without surrounding `/`
  delimiters or flags. It searches anywhere in the message; `^` and `$` anchor
  the match. For example, `timeout|connection refused` matches either phrase.
- Regex compilation errors must be shown as validation errors, not treated as
  zero matches or silently converted to literal searches.
- A line with `parsed: null` uses its original `text` for message matching.
  It does not match date-time, thread, level, or class conditions. For parsed
  lines, message matching must not search the timestamp or other fields.
- Empty literal and wildcard values are valid: an empty contains value matches
  any message, and an empty wildcard matches only an empty message. An empty
  regex is rejected to avoid accidentally applying a match-all pattern.
- The initial phase matched physical lines independently. Multiline entry
  grouping now follows [MULTILINE_ENTRIES.md](./MULTILINE_ENTRIES.md).

## 4. Boolean expressions and filter tree

- A condition is one search construct.
- Sibling conditions are `OR` alternatives.
- A child condition is combined with its parent using `AND`. Multiple children
  are sibling alternatives, so a branch is `parent AND (child A OR child B)`.
- Conditions can be cloned, disabled, deleted, reordered, indented under a
  preceding sibling, and moved out to the parent's sibling level.
- A disabled condition disables its complete branch and is excluded from
  validation and matching.
- No active conditions means no filter. A disabled branch must not
  accidentally cause sibling alternatives to match every line.
- A parent with one child requires both conditions to match.
- Invalid conditions anywhere in the expression block Apply, even if another
  branch would match. Do not silently drop invalid conditions.
- `AND` and `OR` inside values are ordinary text, not operators. This phase
  uses a condition builder rather than a free-form query language.

For `(level = ERROR OR level = WARN) AND message contains timeout`, create
`message contains timeout` as a root filter and add ERROR and WARN as its two
children. The equivalent framework-neutral browser-state representation is:

```json
{
  "operator": "OR",
  "children": [
    {
      "field": "message",
      "operator": "contains",
      "value": "timeout",
      "children": [
        { "field": "level", "operator": "equals", "value": "ERROR", "children": [] },
        { "field": "level", "operator": "equals", "value": "WARN", "children": [] }
      ]
    }
  ]
}
```

This is not a new HTTP request contract or a saved-filter format.

## 5. Frontend requirements

- Add a compact tree above the existing log viewer. Selecting a tree element
  exposes its field, operator, and value inputs in an editing area below the
  tree. Date ranges expose separate start and end inputs.
- Label root elements as `OR` and descendants as `AND`. Provide keyboard-
  operable controls for add, clone, enable/disable, delete, reorder, indent,
  and outdent.
- Provide Apply and Clear actions. Editing a draft does not change the last
  successfully applied results until Apply succeeds.
- Disable Apply when no file is loaded or the draft is invalid. Explain
  validation failures next to the relevant controls using accessible text.
- Display `Showing N of M buffered lines`, retaining the existing total-file
  count and truncation warning. State explicitly that truncated lines are not
  searched.
- Distinguish no matching lines from no loaded file and an empty uploaded file.
- Display matching lines using the existing viewer, without renumbering,
  sorting, or hiding individual fields.
- Keep filtering cancellable and off the UI thread. Run regex matching in a
  worker that can be terminated; a fixed 1,000 ms execution limit applies to
  each evaluation after worker initialization. On timeout, report an explicit
  error and retain the last successful results, with no partial result set.
- Clear, a new Apply, or a successful upload must cancel or invalidate pending
  work so stale results cannot overwrite the current view.
- Controls must be keyboard-operable and have associated labels.

## 6. Implementation boundaries and API compatibility

Filtering is browser-local over the upload response already held by Vue. Do not
introduce a search endpoint, duplicate backend matching logic, or re-upload a
file to change filters.

| Requirement | Backend/API impact | Frontend impact | Verification |
|-------------|--------------------|-----------------|--------------|
| Field conditions | Reuse Phase 1A fields unchanged | Pure validation and matching helpers | Field and operator unit tests |
| Wildcards and regex | None | Explicit match modes and cancellable worker | Escapes, invalid patterns, timeout tests |
| `AND`/`OR` | None | Filter tree and expression evaluator | Recursive tree truth-table tests |
| Result display | Preserve upload contract and buffer | Derive visible lines without mutating source | Counts, ordering, clear, empty-state tests |
| File replacement | Preserve successful replacement behavior | Reset filters and invalidate pending work | Upload and stale-result regression tests |

Keep runtime code under `src/frontend/src/`, reusable controls under
`components/`, and search evaluation separate from Vue presentation. Use emitted
events for parent-owned expression state. Hardcode the behavior defined here;
do not introduce settings or a generic query-language framework.

`POST /api/log` continues to accept multipart field `file` and returns the
existing `filename`, `lines`, `truncated`, and `total_lines` fields. Each line
retains `number`, `text`, and `parsed`. `GET /` continues to serve the frontend.

## 7. Out of scope

- Database-field filters, custom formats, or parser configuration.
- Searching beyond the retained buffer, server-side indexes, or live tailing.
- Saved filters, search history, preferences, or persistent query state.
- Free-form query syntax, implicit precedence, `NOT`, or arbitrary scripting.
- Sorting, exports, or match highlighting.
- Databases, configuration files, authentication, logging, or monitoring.

## 8. Acceptance criteria

- Each field and operator in section 3 filters the retained lines correctly.
- Date-time equality, millisecond precision, inclusive range endpoints,
  one-sided ranges, reversed bounds, and invalid dates are covered.
- Thread and class can match exact values and substrings; level matching
  supports standard and unknown levels without normalization.
- Literal, wildcard, and regex modes are demonstrably distinct, with tests
  for `*`, `?`, escaped metacharacters, anchors, alternation, and invalid input.
- Message searches include unmatched lines but never other fields of a parsed
  line. Structured-field conditions never match unmatched lines.
- Tests cover sibling `OR`, child `AND`, recursive branches, disabled filters,
  empty expressions, cloning, moving, and invalid active conditions.
- For `(level = ERROR OR level = WARN) AND message contains timeout`, ERROR
  and WARN timeout lines match, while INFO timeout and ERROR success lines do
  not. For `thread = worker-1 OR class contains Emailer`, either field can
  independently make a line match.
- Clear restores all buffered lines with original numbers, text, and colors.
  Filtering does not mutate upload metadata or include lines beyond 10,000.
- Zero matches, an empty file, and no loaded file have distinct visible states.
- A new successful upload clears filters; stale or cancelled work cannot
  overwrite newer results. Invalid patterns and timeouts show errors without
  replacing the last successful result set.
- A deliberately expensive regex cannot freeze the UI and is terminated at
  the defined execution limit.
- Search unit/component tests, the backend regression suite, and the
  production frontend build pass on Windows. Exercise the Flask entry point
  and existing upload contract, then verify the primary filter workflow in
  the browser.
