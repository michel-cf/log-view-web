# Phase 1 Specification: Minimum Viable Product

## 1. Purpose

Phase 1 delivers a working proof of concept for viewing plain-text log files in a browser. The application is intended for a single user on Windows and must provide a simple path from selecting a local log file to viewing its contents line by line.

This phase establishes the smallest useful application structure. It intentionally favors hardcoded behavior and a small implementation over configurability, persistence, authentication, and operational features.

## 2. Scope

### In scope

- Flask backend with routes for serving the application and reading log files.
- Vue.js frontend with file selection and log viewing screens.
- Plain-text log file loading.
- Line-by-line display in the browser.
- A bounded in-memory line buffer for the currently viewed file.
- Basic navigation and styling.
- Windows-only support.

### Out of scope

- Linux or other operating-system support.
- Configuration files or environment-based application settings.
- Database storage.
- User accounts, authentication, authorization, or sessions.
- Search, filtering, highlighting, export, or saved views.
- Structured log formats such as JSON or XML.
- Application logging, monitoring, metrics, or health dashboards.
- Background ingestion, multi-user access, or concurrent-user guarantees.
- Production deployment, TLS, or reverse-proxy configuration.

## 3. User workflow

1. The user opens the application in a browser.
2. The user selects a local plain-text log file using the file picker.
3. The frontend submits the selected file to the backend.
4. The backend reads the file as text, retains only the configured in-memory line buffer, and returns the available lines.
5. The frontend displays the lines in order, preserving line boundaries and showing line numbers.
6. The user can select another file to replace the current in-memory view.

The MVP does not retain files or views after the current request/application process ends.

## 4. Functional requirements

### 4.1 Backend

- The backend shall be implemented with Flask.
- `GET /` shall serve the Vue application.
- `POST /api/log` shall accept one uploaded plain-text file.
- The upload field name shall be `file`.
- A successful response shall return JSON in this shape:

  ```json
  {
    "filename": "application.log",
    "lines": [
      { "number": 1, "text": "first line" },
      { "number": 2, "text": "second line" }
    ],
    "truncated": false,
    "total_lines": 2
  }
  ```

- `lines` shall preserve source order and use one-based line numbers.
- The backend shall read the file directly and shall not write it to a database.
- The backend shall keep only the current view in memory. Loading a new file replaces the previous view.
- The line-buffer size shall be a hardcoded application constant. The initial value is `10,000` lines.
- If the file contains more lines than the buffer, the response shall contain the first `10,000` lines and set `truncated` to `true`.
- The backend shall support UTF-8 text and tolerate a UTF-8 BOM.
- The backend shall not parse timestamps, levels, JSON, XML, or other log-specific structure.

### 4.2 Frontend

- The frontend shall be implemented with Vue.js.
- The main view shall contain:
  - Application title.
  - File picker.
  - Load/select action.
  - Current filename or an empty-state message.
  - Log content area.
  - A visible message when the in-memory buffer truncates the file.
- The log content area shall display one row per returned line.
- Each row shall display its one-based line number and text using a readable monospace style.
- Long lines shall remain readable without breaking the application layout; horizontal scrolling is acceptable.
- The interface shall remain usable when no file has been selected.
- Selecting another file shall clear or replace the previous view while the new file is loaded.
- The frontend shall show a basic user-visible failure message when the upload request cannot be completed.

### 4.3 Styling and navigation

- Styling shall be intentionally minimal and local to the MVP.
- The layout shall provide a clear distinction between controls and log output.
- Navigation shall be limited to the single log-viewer screen; no routing system is required.

## 5. API contract

### `GET /`

Serves the frontend entry point.

### `POST /api/log`

Request:

- Content type: `multipart/form-data`
- Required part: `file`
- Accepted content: plain text

Success:

- HTTP `200`
- JSON response as defined in section 4.1.

The MVP does not define a formal error taxonomy or error-reporting subsystem. Missing files, unreadable files, and invalid uploads may be reported using a simple HTTP failure response that the frontend converts into a basic message.

## 6. Proposed implementation structure

The implementation should remain small and separable so later phases can add persistence and configuration without changing the user-facing concept:

```text
app/
  __init__.py
  routes.py
  log_reader.py
frontend/
  src/
    App.vue
    main.js
    components/
      FileSelector.vue
      LogViewer.vue
```

The exact paths may follow the existing repository layout. Backend route handling, file reading, and Vue presentation should not be combined into one module or component.

## 7. Non-functional requirements

- Windows is the only supported platform in this phase.
- The application shall run with only the framework essentials already selected for the project.
- No database, configuration file, authentication package, monitoring service, or external log-processing service shall be required.
- Loading a 10 MB plain-text log should complete within the Phase 1 target of two seconds on a typical development machine.
- Normal viewing shall use less than 50 MB of application memory for the Phase 1 target workload.
- The UI shall not render the entire source file when it exceeds the hardcoded line buffer.
- The implementation shall use straightforward, maintainable Python and Vue code rather than introducing abstractions for future phases prematurely.

## 8. Acceptance criteria

Phase 1 is complete when all of the following are true:

- Running the Flask application opens the Vue log-viewer page at `/`.
- A user can select a local plain-text log file and load it without manually entering a path.
- The loaded file is displayed in source order with correct one-based line numbers.
- Empty files produce an empty log view without crashing the page.
- Files larger than `10,000` lines display only the configured buffer and visibly indicate truncation.
- Loading a second file replaces the first file's displayed contents.
- The page remains usable before a file is selected and after a failed load.
- No database, configuration file, user-management flow, authentication, monitoring, or application logging is needed to run the MVP.
- The implementation is verified on Windows using the project's normal development commands.

## 9. Phase 1 completion boundary

Once the acceptance criteria are met, further improvements should be tracked against later roadmap phases rather than added to this MVP. Basic search and filtering are now specified in [Phase 1B](./PHASE1B.md), while authentication and authorization belong to Phase 3.
