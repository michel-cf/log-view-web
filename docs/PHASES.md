# Project Phases

Restrictions in earlier phases describe their original increments, not the
current application. Phase 2 includes the explicitly documented extensions below.

## Phase 1: Minimum Viable Product (MVP)
- Hardcoded, no config files, no database, no user management, no authentication, no authorization, no logging, no monitoring, no error handling
- Single platform (Windows only, later phases will add Linux support)

## Phase 1A: Basic Log Parsing and Highlighting
- Add one hardcoded parser for `<DATE_TIME> [<THREAD>] <LOG_LEVEL> <CLASS> (<DATABASE>) - <MESSAGE>`
- Display parsed fields separately and color-code standard log levels
- Preserve unmatched lines as plain text
- No custom format configuration, search, filtering, or stack-trace grouping

## Phase 1B: Basic Filtering and Search (Complete)
- Filter by date-time, thread, log level, and class
- Search message text using literal substrings, wildcards, and regular expressions
- Combine conditions with explicitly grouped `AND` and `OR` constructs
- Apply or clear filters and show matching counts within the retained buffer
- Preserve upload behavior, source order, original line numbers, and level colors
- No configuration, persistence, saved filters, or full-file search
- Specification: [PHASE1B.md](./specs/PHASE1B.md)

## Phase 2: Basic Functionality (Complete, 2026-12-04)
- Implemented: YAML-configured local log locations and regex file selectors
- Implemented: expandable file sidebar, sizes, refresh, and snapshot loading
- Implemented: SQLite-backed per-file/family parser and buffer preferences
- Implemented: without-database and transaction-ID formats, custom parser editor and preview
- Implemented: YAML-mapped rolled files grouped beneath their log, including gzip/tar.gz reading
- Implemented: SQLite saved filter trees; file/filter selection in URLs; localStorage draft recovery
- Implemented: multiline entry filtering and live tailing of main local files
- Implemented: visible configuration, file, settings, search, browser storage, and connection errors
- Verified: backend/frontend suites, production build, Flask browser suite, and actual server restart recovery
- Boundary: single-user Windows/loopback; shared settings and filters; no persisted log contents or arbitrary UI session state
- Deferred: per-user log-file history until after Phase 3's user system
- Specification: [PHASE2.md](./specs/PHASE2.md)
- Part 2 specification: [PHASE2B.md](./specs/PHASE2B.md)
- Rolled files: [ROLLED_FILES.md](./specs/ROLLED_FILES.md)
- Current extension behavior: [README.md](../README.md)
- Completion evidence and known limitation: [verification record](../README.md#phase-2-completion-record)

## Future direction: Server-side and distributed file viewing
- Configured local server-file snapshots are available in Phase 2 alongside uploads
- Main local files already update in near real time in Phase 2
- Support files hosted on multiple servers
- Use a secure lightweight agent or equivalent service when a remote server cannot be accessed directly
- Search the entire available result instead of limiting search to the configured retained buffer
- Use streaming, incremental processing, or server-side indexing as needed for large and growing files

## Phase 3: User Management
- Implement user authentication and authorization (config file based)
- Isolate user settings, saved filters, browser drafts, and views
- After the user system: add per-user log-file history with authorized reopening, retention, and clearing