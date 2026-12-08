# AI Agent Codebase Map & Modification Guide

This document is optimized for AI coding agents and developers. It provides an immediate structural blueprint, file-by-file responsibilities, and a task-based routing matrix so changes can be made without scanning the entire repository.

---

## 1. System Overview & Technology Stack

| Subsystem | Technology | Location | Entry Point / Build |
| :--- | :--- | :--- | :--- |
| **Backend API** | Python 3.10+, Flask, Werkzeug, PyYAML | `src/log_view_web/` | `python -m log_view_web` / `log_view_web.create_app` |
| **Frontend UI** | Vue 3 (Composition API), Vite | `src/frontend/` | `npm run build` (outputs to `src/log_view_web/static`) |
| **Remote Agent** | Go 1.22+, gRPC, Protocol Buffers | `agent/` | `agent/cmd/log-view-agent/main.go` / `make build` |
| **Protobuf Specs**| Protocol Buffers v3 | `src/proto/remote.proto` | Generates Python (`src/log_view_web/proto/`) & Go (`agent/proto/`) |
| **Tests** | pytest (Backend), Vitest (Frontend), Playwright (E2E) | `tests/`, `src/frontend/tests/` | `pytest`, `npm test`, `npx playwright test` |

---

## 2. Repository File Index & Responsibility Map

### 2.1 Backend (`src/log_view_web/`)
- `__init__.py`: Flask application factory (`create_app`), extension initialization, blueprints registration.
- `__main__.py`: CLI runner when executing `python -m log_view_web`.
- `routes.py`: Flask HTTP routes (`/api/*`), request validation, session management, CSRF validation, response serialization.
- `auth.py`: Authentication engine, `AuthStore`, `AuthProviderManager`, session cookie lifecycle, PBKDF2 verification, OAuth hooks.
- `passwords.py`: CLI password hashing utility (`python -m log_view_web.passwords`), PBKDF2-SHA256 implementation.
- `config.py`: Configuration models (`LogLocation`, server settings), YAML parser, location directory scanning.
- `file_sources.py`: Source abstractions for files (`LocalFileSource`, `RemoteFileSource`), filename sanitation, family grouping, rolled log handling.
- `log_reader.py`: Low-level log file reading, reverse buffer chunking, line bounds, decompression (`.gz`, `.zip`, `.tar`), log search slicing.
- `log_parser.py`: Log format detection, timestamp/level/message regex parsing, parser format definitions (`PARSER_FORMATS`).
- `live.py`: WebSocket / SSE live tail stream handling, client subscriber management, tail notification fan-out.
- `remote_client.py`: gRPC client connector for querying remote `log-view-agent` instances over mTLS/TLS/Insecure.
- `saved_filters.py`: Saved search filter persistence, validation, JSON tree normalization.
- `settings.py`: SQLite-backed runtime settings (`SettingsStore`), file identity matching, parser overrides.
- `proto/`: Generated Python gRPC stubs (`remote_pb2.py`, `remote_pb2_grpc.py`).

### 2.2 Frontend SPA (`src/frontend/src/`)
- `main.js`: Vue application mount and bootstrap.
- `App.vue`: Root component coordinating top-level state: active location, selected file, search query, active parser, auth status.
- `auth.js`: Reactive authentication store, login/logout, CSRF header tracking.
- `search.js` & `searchRunner.js`: Search pipeline, query parsing, filter condition matching.
- `search.worker.js`: Web Worker offloading CPU-heavy log filtering and regex matching off the main thread.
- `filterTree.js`: Filter AST evaluator supporting nested AND/OR/NOT logic blocks and condition groups.
- `savedFilters.js`: Saved filter client store, local/remote synchronization.
- `liveTail.js`: WebSocket client for real-time log appending, auto-scroll triggers, reconnect backoff.
- `styles.css`: Global application styles and themes.
- **Components (`src/frontend/src/components/`)**:
  - `LogViewer.vue`: Virtualized log row renderer, line numbers, timestamp/level formatting, multiline folding, highlight tags.
  - `SearchFilters.vue`: Search bar, filter tree builder toggle, parser format dropdown.
  - `FilterCondition.vue`: Individual filter rule input (Field, Operator, Value, Case sensitivity).
  - `FilterTreeNode.vue`: Recursive node renderer for compound boolean filter trees.
  - `FileSelector.vue`: Log file dropdown, rolled file group selector, upload trigger.
  - `FileLocations.vue`: Configured location browser sidebar / tree.
  - `FileConfigurationDialog.vue`: Per-file parser and encoding settings modal.
  - `ConfigurationDialog.vue`: Global server configuration and settings modal.
  - `ParserSettings.vue`: Custom regex format builder and test runner.
  - `SavedFilterDialog.vue`: Save, rename, delete, and load filter presets.
  - `AuthGate.vue`: Login screen and credentials form.
  - `SourceFileButton.vue`: Toggle button to view raw source files or open in external viewer.

### 2.3 Remote Log Agent (`agent/`)
- `cmd/log-view-agent/main.go`: Agent executable entrypoint, flag parsing, gRPC server bootstrap.
- `internal/grpc/server.go`: gRPC service implementation handling RPCs (`ListFiles`, `ReadLog`, `TailLog`).
- `internal/reader/reader.go`: High-performance Go file reader, reverse chunk reader, file watcher for live tailing.
- `internal/service/service.go`: Business logic coordinating reader sessions and access control.
- `proto/`: Generated Go gRPC stubs (`remote.pb.go`, `remote_grpc.pb.go`).

### 2.4 Test Suites
- `tests/`:
  - `test_routes.py`: Flask API endpoint integration tests.
  - `test_log_reader.py`: File reading, seek offsets, buffer sizes, compression tests.
  - `test_log_parser.py`: Regex extraction, multiline parsing, format detection.
  - `test_file_sources.py`: Path resolution, rolled files, archives.
  - `test_auth.py`: Authentication, sessions, CSRF, providers.
  - `test_remote_client.py`: gRPC client communications.
  - `test_live.py`: WebSocket live tail tests.
  - `test_saved_filters.py`: Filter persistence and tree evaluation.
  - `test_settings.py`: SQLite settings store.
- `src/frontend/tests/`:
  - `filterTree.test.js`: Unit tests for boolean filter tree AST.
  - `liveTail.test.js`: Unit tests for live tail message processing.
  - `search.test.js` & `searchRunner.test.js`: Search worker and filtering unit tests.
  - `browser/*.spec.js`: Playwright end-to-end browser specifications.

---

## 3. Task-to-File Modification Routing Matrix

Use this matrix to jump directly to the files responsible for specific features or bug fixes.

| Area / Feature | Files to Inspect & Modify | Relevant Tests to Run |
| :--- | :--- | :--- |
| **New API Route / Endpoint** | `src/log_view_web/routes.py` | `pytest tests/test_routes.py` |
| **Log Parsing / Regex / Formats** | `src/log_view_web/log_parser.py`<br>`src/frontend/src/components/ParserSettings.vue` | `pytest tests/test_log_parser.py`<br>`pytest tests/test_parser_formats.py` |
| **File Reading, Buffering, Archives** | `src/log_view_web/log_reader.py`<br>`src/log_view_web/file_sources.py` | `pytest tests/test_log_reader.py`<br>`pytest tests/test_file_sources.py`<br>`pytest tests/test_archives.py` |
| **Multiline Logs & Rolled Files** | `src/log_view_web/file_sources.py`<br>`src/frontend/src/components/FileSelector.vue` | `pytest tests/test_rolled_files.py`<br>`npx playwright test multiline-entries` |
| **Authentication & User Sessions** | `src/log_view_web/auth.py`<br>`src/log_view_web/routes.py`<br>`src/frontend/src/auth.js`<br>`src/frontend/src/components/AuthGate.vue` | `pytest tests/test_auth.py`<br>`npx playwright test auth` |
| **Live Log Tailing / Streaming** | `src/log_view_web/live.py`<br>`src/frontend/src/liveTail.js`<br>`agent/internal/reader/reader.go` | `pytest tests/test_live.py`<br>`npm test -- src/frontend/tests/liveTail.test.js`<br>`npx playwright test live-tail` |
| **Log Search & Filter Logic** | `src/frontend/src/search.js`<br>`src/frontend/src/search.worker.js`<br>`src/frontend/src/searchRunner.js`<br>`src/frontend/src/filterTree.js` | `npm test -- src/frontend/tests/search.test.js`<br>`npm test -- src/frontend/tests/filterTree.test.js`<br>`npx playwright test search` |
| **Log Viewer UI / Rendering** | `src/frontend/src/components/LogViewer.vue`<br>`src/frontend/src/App.vue` | `npx playwright test` |
| **Saved Filters Management** | `src/log_view_web/saved_filters.py`<br>`src/frontend/src/savedFilters.js`<br>`src/frontend/src/components/SavedFilterDialog.vue` | `pytest tests/test_saved_filters.py`<br>`npm test -- src/frontend/tests/savedFilters.test.js` |
| **Remote gRPC Agent Service** | `agent/internal/grpc/server.go`<br>`agent/internal/reader/reader.go`<br>`src/log_view_web/remote_client.py`<br>`src/proto/remote.proto` | `go test ./agent/...`<br>`pytest tests/test_remote_client.py` |
| **Configuration & Locations** | `src/log_view_web/config.py`<br>`src/log_view_web/settings.py`<br>`src/frontend/src/components/ConfigurationDialog.vue` | `pytest tests/test_config.py`<br>`pytest tests/test_settings.py` |

---

## 4. Architectural Invariants & Code Conventions

1. **Layer Separation**:
   - HTTP routing and request validation reside exclusively in `src/log_view_web/routes.py`.
   - File manipulation and parsing logic must not import Flask `request` or `current_app`; keep them pure and reusable.
   - API endpoints must return framework-neutral JSON.

2. **Frontend State & Workers**:
   - Heavy log parsing and filtering must be delegated to `search.worker.js` to prevent freezing the UI thread.
   - UI components emit events up to `App.vue` or use focused utility stores (`auth.js`, `liveTail.js`).

3. **Remote Protocol (gRPC)**:
   - When modifying `src/proto/remote.proto`, regenerate both Python and Go stubs:
     - Python: `python -m grpc_tools.protoc -I src/proto --python_out=src/log_view_web/proto --grpc_python_out=src/log_view_web/proto src/proto/remote.proto`
     - Go: `protoc --go_out=agent/proto --go-grpc_out=agent/proto --proto_path=src/proto src/proto/remote.proto`

4. **Security & Session Invariants**:
   - Mutation requests (POST, PUT, DELETE) require a valid `X-CSRF-Token` header matching the active session cookie.
   - Never expose raw host filesystem paths outside configured `LogLocation` boundaries.

---

## 5. Development & Test Commands

```bash
# Run all backend unit and integration tests
pytest

# Run a specific backend test module
pytest tests/test_log_reader.py

# Build frontend production bundle (Vite -> src/log_view_web/static)
cd src/frontend && npm run build && cd ../..

# Run frontend unit tests (Vitest)
cd src/frontend && npm test && cd ../..

# Run browser E2E tests (Playwright)
cd src/frontend && npx playwright test && cd ../..

# Run Go agent tests
cd agent && go test ./... && cd ..
```
