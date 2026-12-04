# Phase 2 Part 2: Persistent Per-File Parser Settings

## Later extensions included at Phase 2 completion

The scope and criteria below record the original parser-preference increment.
The completed baseline also includes a SQLite-backed global parser editor with
regex previews, per-file/family buffer preferences, saved filter trees, URL and
localStorage recovery, and main-file live tailing. These implemented extensions
supersede the original exclusions of arbitrary regex editing, saved searches,
and live tailing. YAML remains administrator-owned location configuration.

The UI now exposes **Configure current log file**, then **Save and apply
settings** for format and buffer selection. Applicable named filters are
reapplied after successful file/settings loads; unsaved edits are reset.
Settings and filters are still shared by the single-user instance. No log
contents, accounts, or history are persisted. Per-user history follows Phase 3.
See the [current behavior and verification record](../../README.md).

## Scope

Store user-selected parser formats in SQLite. This remains a single-user
application: preferences are shared by anyone accessing the instance, not
authenticated user profiles. YAML remains the administrator-owned location
configuration. No account system, arbitrary regex editor, saved searches,
log-content persistence, history, or live tailing is introduced.

The [rolled-file extension](./ROLLED_FILES.md) makes configured rolls share the
parent log's preference; ungrouped files retain the behavior below.

## Acceptance criteria

- Unconfigured files use the existing parser unchanged (`default`):
  `<DATE_TIME> [<THREAD>] <LEVEL> <CLASS> (<DATABASE>) - <MESSAGE>`.
- Add `without_database`:
  `<DATE_TIME> [<THREAD>] <LEVEL> <CLASS> - <MESSAGE>`.
  Accept padded levels and dotted class names including `.SysOut`/`.SysErr`.
  Timestamps retain the existing millisecond format. Preserve tabs and
  indentation inside the message, original text, and unmatched lines.
- Alternative parsed lines have `database: null`; the viewer omits database
  parentheses entirely. The default parser still supports empty database names.
  Existing level colors, field filters, buffer limits and UTF-8/BOM behavior apply.
- A loaded file exposes a labeled format selector and **Save and apply format**.
  Draft changes do not affect the view. Applying reloads the file using the
  selected format, persists the setting, then replaces the view and clears
  searches. Server files are reread; uploads use the retained browser File.
- Save only after a successful read/parse. Read, validation, or SQLite failures
  show an error and leave the prior view, results and persisted preference intact.
  Disable loading and format controls during an operation.
- Settings survive browser reloads and application restarts. Server files are
  keyed by normalized absolute path, so equal basenames in different locations
  are independent. Upload preferences use the browser-supplied basename in a
  separate namespace (same-named uploads share a preference).
- Choosing the default removes the stored override. Never persist log text.
- Create the SQLite file and parent directory at startup, using the stdlib.
  Default: `instance/settings.sqlite3` under the working directory; override
  with `LOG_VIEW_WEB_DATABASE`. Unavailable/corrupt databases fail startup
  explicitly; request-time database errors return JSON 503 without falling
  back to defaults. Connections close after each operation and writes transact.
- Keep the service on loopback: there is no authentication.

## Contracts

- `GET /api/parser-formats` returns
  `{"formats": [{"id": "default", "name": "Default (with database)"}, ...]}`.
- `POST /api/log` keeps multipart `file`, optionally accepting `parser_format`.
- `POST /api/locations/<id>/log` keeps JSON `filename`, optionally accepting
  `parser_format`. Arbitrary paths and ineligible files remain rejected.
- Omitting `parser_format` loads the saved selection or default, without writing.
  Providing it validates, loads, and saves that selection. Empty, null, and
  unknown values are 400 errors, not default selections.
- Log responses add `parser_format`; all existing fields retain their meaning.

## Transaction-ID format extension

- Add `with_transaction_id` (UI: **With transaction ID**) for
  `<DATE_TIME> [<THREAD>] <LEVEL> txId=<TRANSACTION_ID> <CLASS> - <MESSAGE>`.
  It has no database field. Accept padded levels and an ID that may be blank.
  Preserve case and do not interpret IDs as UUID objects. Also accept the
  observed compact UUID form with no whitespace between level, `txId`, UUID,
  and class; the canonical UUID shape provides its unambiguous boundary. Also
  accept compact blank-ID lines as `LEVELtxId=<CLASS> - <MESSAGE>`.
- All parsed responses add `transaction_id`: the captured ID without `txId=`,
  or `null` for formats that do not contain this field. Existing parser
  defaults, saved choices and original line text remain unchanged.
- Render `txId=<ID>` between the level and class. Do not infer an ID from
  message content or unmatched lines. The message and class remain separate.
- Add **Transaction ID** to the filter field list, with case-sensitive literal
  **Equals** and **Contains**. Equals matches the complete ID; users enter
  the ID without `txId=`. **Equals** with an empty query matches parsed blank
  IDs; null/missing IDs and unparsed lines never match. Empty **Contains**
  follows literal substring semantics and matches every parsed transaction ID.
  Use the existing worker, Boolean tree and buffer scope.
- The new format uses existing SQLite preferences, upload/server loading and
  rolled-family inheritance. No database migration or new endpoint is needed.

## Requirement mapping

| Requirement | Backend | Frontend | Verification |
|-------------|---------|----------|--------------|
| Alternate parser | Named built-in formats, optional database field; reader format argument | Omit absent database, retain rendering and search | Parser, reader, API and browser field tests |
| Persistent user settings | SQLite table keyed by source namespace and file identity | Save/apply and restore selected format on load | Restart, default reset, path/upload isolation tests |
| Atomic successful replacement | Read then transactional save then replace; explicit errors | Shared load flow; retain upload File and previous view | Invalid format, unreadable file, database failure, browser regressions |
| Deployment | Configurable database path and startup initialization | Format discovery errors visible | Isolated test databases, Flask entry point and production build |
| Transaction IDs | Built-in parser, nullable field, saved format selection | Separate ID rendering and exact/substring filter via shared field registry | Sample parser/API tests, persistence/roll tests, matching and browser regressions |
