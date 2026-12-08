# Developer Guide

This guide covers setting up a local development environment, building the frontend, running backend and browser test suites, and understanding the codebase structure of **Log View Web**.

For end-user instructions on running, configuring, and using the web interface, see [README.md](README.md) and [USER_GUIDE.md](USER_GUIDE.md).

---

## Development Prerequisites

- **Python:** 3.10 or later
- **Node.js:** 22 or later (includes `npm`)
- **Git**

---

## Local Development Setup

### 1. Clone Repository & Setup Python Environment

On **Linux / macOS (bash)**:

```bash
# Create and activate virtual environment
python3 -m venv .venv
source .venv/bin/activate  # or use ./.venv/bin/python directly

# Install backend package with development dependencies
./.venv/bin/pip install -e ".[dev]"
```

On **Windows (PowerShell)**:

```powershell
# Create virtual environment
python -m venv .venv

# Install backend package with development dependencies
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

### 2. Frontend Setup & Build

The frontend is built using Vue 3 and Vite.  The compiled production assets are output to `src/frontend/dist` and served directly by Flask during local development (and bundled into `log_view_web/frontend_dist` when building release wheels).

On **Linux / macOS (bash)**:

```bash
cd src/frontend
npm install
npm run build
cd ../..
```

On **Windows (PowerShell)**:

```powershell
Set-Location .\src\frontend
npm.cmd install
npm.cmd run build
Set-Location ..\..
```

### 3. Setup User Authentication

Create a `users.yaml` file in the project root with at least one user account:

```yaml
users:
  developer: 'PASTE_THE_COMPLETE_GENERATED_HASH_HERE'
```

Generate the PBKDF2-SHA256 password hash using the interactive CLI utility:

On **Linux / macOS (bash)**:

```bash
./.venv/bin/python -m log_view_web.passwords
```

On **Windows (PowerShell)**:

```powershell
.\.venv\Scripts\python.exe -m log_view_web.passwords
```

### 4. Running the Development Server

Start the Flask application:

On **Linux / macOS (bash)**:

```bash
./.venv/bin/python -m log_view_web
```

On **Windows (PowerShell)**:

```powershell
.\.venv\Scripts\python.exe -m log_view_web
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000) in your web browser.

#### Vite Dev Server (Hot Module Replacement)

When actively developing the frontend, you can run the Vite dev server with proxying to Flask:

```bash
# Terminal 1 (Flask API backend):
./.venv/bin/python -m log_view_web

# Terminal 2 (Vite dev server with HMR):
cd src/frontend
npm run dev
```

The Vite dev server proxies API and Socket.IO requests to port `5000`. Rebuild production assets (`npm run build`) before committing frontend changes.

---

## Testing & Verification

### Running Backend Tests

Backend tests are written with `pytest` and cover API contracts, authentication, file sources, archive streaming, search parsing, and live tails.

On **Linux / macOS (bash)**:

```bash
./.venv/bin/pytest
```

On **Windows (PowerShell)**:

```powershell
.\.venv\Scripts\python.exe -m pytest
```

### Running Frontend Unit Tests

Frontend tests validate search expression evaluation, multiline grouping, and filter worker logic:

On **Linux / macOS (bash)**:

```bash
cd src/frontend
npm test
```

On **Windows (PowerShell)**:

```powershell
Set-Location .\src\frontend
npm.cmd test
```

### Running Browser End-to-End Tests

Browser integration tests use Playwright in Chromium to exercise the UI against a live Flask instance on port `5057`.

1. If Chromium is not installed for Playwright, install it:

   ```bash
   cd src/frontend
   npx playwright install chromium
   ```

2. Run the browser test suite:

   ```bash
   cd src/frontend
   npm run build
   npm run test:browser
   ```

The browser test suite automatically spins up and tears down an isolated Flask server instance using dedicated test fixtures and temporary SQLite databases.

Both the Flask server and archive fixtures use the repository's `.venv` Python
(`Scripts/python.exe` on Windows, `bin/python` on Linux/macOS). Set `PYTHON_BIN`
to override the executable; CI uses `PYTHON_BIN=python` with its installed backend.

---

## Platform Verification Records

### Linux Compatibility Verification

Verified on Linux (Python 3.12) on **2026-12-05**:

| Check | Command / Procedure | Result |
| --- | --- | --- |
| Backend test suite | `./.venv/bin/pytest` from repository root | 349 passed, 0 skipped |
| Symlink exclusion & security rejection | `./.venv/bin/pytest tests/test_file_sources.py -k test_symlinks_are_not_listed_or_loaded` | Passed |

On Linux, symlinks in configured log directories are verified to be excluded from directory listings (`GET /api/locations`) and rejected with a `404` status when requested directly (`POST /api/locations/<id>/log`).

### Windows Verification

Verified on Windows on **2026-12-04**:

| Check | Command / Procedure | Result |
| --- | --- | --- |
| Backend contracts & persistence | `.\.venv\Scripts\python.exe -m pytest` | 318 passed, 1 skipped (symlink test requires elevated developer privileges on Windows) |
| Frontend unit tests | `npm.cmd test` | 27 passed |
| Production asset build | `npm.cmd run build` | Passed |
| Browser workflows in Chromium | `npm.cmd run test:browser` | 45 passed |
| Server process restart & state recovery | Isolated database and configuration restart | Passed |

---

## Project Structure

```text
log-view-web/
├── pyproject.toml              # Python package metadata, dependencies, and entrypoints
├── log-view-web.example.yaml   # Sample log location and server configuration
├── log-view-web.yaml           # Local server configuration (ignored by Git)
├── users.yaml                  # Local user accounts with hashed passwords (ignored by Git)
├── instance/                   # Runtime SQLite databases (auth.sqlite3, settings.sqlite3)
├── src/
│   ├── log_view_web/           # Python backend (Flask application)
│   │   ├── __init__.py         # Package initialization
│   │   ├── __main__.py         # CLI entrypoint for `python -m log_view_web`
│   │   ├── auth.py             # User authentication, session tokens, and CSRF protection
│   │   ├── config.py           # YAML configuration loading and validation
│   │   ├── locations.py        # Log locations discovery, selectors, and rolled file rules
│   │   ├── parsers.py          # Log regex parsing and timestamp normalization
│   │   ├── passwords.py        # Password hashing utility CLI
│   │   ├── reader.py           # Log reading, UTF-8 decoding, and archive streaming (gzip/tar)
│   │   ├── routes.py           # REST API endpoints and static file serving
│   │   ├── settings.py         # SQLite settings and saved filters storage
│   │   ├── sockets.py          # Flask-SocketIO live-tail WebSocket handlers
│   │   └── static/             # Built frontend assets served by Flask
│   └── frontend/               # Vue 3 frontend source and toolchain
│       ├── package.json        # Frontend dependencies and npm scripts
│       ├── vite.config.js      # Vite build and proxy configuration
│       ├── src/                # Vue components, state stores, and filter worker
│       └── tests/              # Frontend unit tests and Playwright browser tests
├── tests/                      # Backend pytest suite
│   └── fixtures/               # Test configuration and sample log files
└── docs/                       # Project specifications and architecture notes
```

---

## Preparing for Git

The root `.gitignore` excludes:
- Python virtual environments (`.venv/`) and build/cache artifacts (`__pycache__/`, `*.egg-info`)
- Frontend `node_modules/` and build output directories
- Machine-local configuration files (`log-view-web.yaml`, `users.yaml`)
- Runtime SQLite databases and sidecars (`instance/*.sqlite3*`, `auth.sqlite3*`)
- Test report artifacts and IDE configuration files

Always copy `log-view-web.example.yaml` to `log-view-web.yaml` after a fresh checkout. Never commit real credentials or private log files.
