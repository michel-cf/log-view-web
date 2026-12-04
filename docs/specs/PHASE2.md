# Phase 2: Configured Local Log Locations

This first Phase 2 increment adds YAML configuration and browsing/loading of
files on the application host. SQLite, preferences, history, live tailing,
remote agents, and configuration editing in the browser are not part of this
increment. Local server-file snapshots are brought forward from Phase 6 by
explicit user request.

Part 2 adds SQLite-backed per-file parser preferences as specified in
[PHASE2B.md](./PHASE2B.md); the exclusions above describe only the first increment.
Rolled-file rules, nested grouping, and compressed reading extend this contract
as specified in [ROLLED_FILES.md](./ROLLED_FILES.md).

## Completed Phase 2 baseline

Phase 2 was verified on Windows on 2026-12-04. The configuration and acceptance
criteria below describe the original location-browsing increment. Later
implemented extensions supersede its exclusions of live tailing, configurable
parsers, saved filters, and configurable buffer sizes:

- Main uncompressed local files use live tails; uploads, rolls, and compressed
  files remain snapshots. Buffers default to 10,000 physical lines and can be
  configured globally or per file/family.
- SQLite stores parser definitions, file/family settings, and named filter
  trees. Browser configuration edits parsers, not YAML log locations.
- File/filter URL parameters restore selections. Browser localStorage restores
  drafts for each location/file/filter combination; a clean browser uses the
  saved definition. Successful loads reset unsaved edits but reapply applicable
  named filters. Upload contents and arbitrary UI session state are not saved.
- Configuration, file, database, search, browser storage, and connection
  failures are visible. Failed file loads/settings writes preserve prior
  successful state; invalid startup configuration/databases fail explicitly.

The current extension contracts and completion evidence are in the
[README](../../README.md#phase-2-completion-record), with behavior documented in
its feature sections. No further session-recovery implementation is needed for
Phase 2. Log-file history is deferred until after Phase 3's user system;
authentication, remote sources, and full-file search remain outside this phase.

## Configuration

Load `log-view-web.yaml` from the working directory at startup. The
`LOG_VIEW_WEB_CONFIG` environment variable can select another file. An absent
default file means no configured locations; an explicitly selected missing
file, unreadable file, invalid YAML/schema, or invalid regex fails startup with
an explanatory error. Restart the application after configuration changes.

```yaml
locations:
  - id: application
    name: Application logs
    base_path: 'C:\logs\application'
    selectors:
      - '.*\.log'
      - 'server\.log\.\d+'
```

`locations` is a list (empty is allowed). Each location has a unique `id`
(ASCII letters, digits, underscores, hyphens), an optional nonempty `name`
(defaults to its ID), a nonempty `base_path`, and a nonempty list of nonempty
regex `selectors`. Unknown keys and duplicate YAML keys are errors.
Relative base paths resolve against the YAML file's directory, not the process
working directory. Selectors use Python regex, case-sensitive full matches
against immediate filenames, with OR semantics. Inline regex flags such as
`(?i)` are supported. There is no recursion, glob expansion, environment
expansion, or parser configuration.

Only regular, non-symlink files directly within a configured directory are
eligible. A directory need not exist at startup; unavailable locations remain
visible with an error. Configuration is trusted administrator input; run the
unauthenticated prototype on loopback only.

## Original increment API and UI acceptance criteria

- `GET /api/locations` returns `{"locations": [...]}` in configuration order.
  Each location has `id`, `name`, resolved `base_path`, `files`, and `error`
  (`null` when available). Files have `name` and byte `size`, sorted by name.
  Overlapping selectors do not duplicate files. A failed directory scan returns
  no files and a visible per-location error, without hiding other locations.
- `POST /api/locations/<id>/log`, JSON `{"filename": "application.log"}`,
  revalidates the location, filename, selector match, and file boundary at
  load time. Clients cannot supply arbitrary paths, traverse directories, read
  nonmatching files, or follow symlinks. Invalid requests return JSON errors
  (400); unknown locations or unavailable/ineligible files return 404; read
  failures return 400. Responses must not replace the current view on failure.
- Successful loads reuse the existing upload response shape, parser, UTF-8/BOM
  support, full line counting, and first-10,000-line buffering. The response
  filename identifies the full configured file path. Uploads remain supported.
- An accessible left-hand Files sidebar shows expandable location names/base
  paths, matching filenames and human-readable sizes. It provides refresh,
  loading, empty, failure, and selected-file states. Refresh rescans files, not
  configuration. Clicking a file loads a snapshot in the existing viewer.
- A successful upload or server-file load clears filters and pending searches.
  Failure retains the prior view, filters, and selection. File-loading controls
  are disabled during a load. The sidebar stacks above the viewer on narrow
  screens.
- A successful configured-file load writes its location ID and filename to the
  URL query string. Opening, reloading, bookmarking, or sharing that URL loads
  the same configured file automatically. Uploads remove those query
  parameters, and failed loads do not replace the last successful URL.

## Requirement mapping

| Requirement | Backend | Frontend | Verification |
|-------------|---------|----------|--------------|
| YAML locations and selectors | Immutable config values, startup validation | Empty configuration guidance | Schema, regex, path and startup tests |
| Discover configured files | Directory scan and listing endpoint | Expandable sidebar, sizes, refresh | Multiple locations, OR/deduplication, missing directories, browser states |
| Select a configured file | Constrained resolution, existing reader and response | Shared load flow and selection | Traversal, symlinks, encoding, buffering, API and browser tests |
| Preserve viewer behavior | Keep upload/parser contracts | Cancel search; reset only on success | Existing suites plus load-failure/filter regressions |

Run the backend suite, frontend unit tests and production build on Windows.
Exercise Flask's entry point and both new API endpoints through the browser
suite using isolated fixture log locations.
