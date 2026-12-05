# Project Roadmap: Log View Web

A standalone log file viewer for Windows and Linux, providing efficient real-time analysis without requiring complex infrastructure like ELK stack.

## Vision
Build a lightweight, responsive log file viewer that enables developers, system administrators, and analysts to quickly view, search, filter, and analyze log files with minimal resource overhead. The application reads log files directly without loading entire files into databases, ensuring fast performance even with large log files.

**Tech Stack:** Python, Flask, Vue.js

Phase constraints describe their original increments. The completed Phase 2
baseline below includes later extensions brought forward from other phases.

---

## Phase 1: Minimum Viable Product (MVP)
**Status:** Complete  
**Goal:** Establish core application structure with basic log viewing capability

### Objectives
- Create hardcoded, minimal implementation
- Single platform support (Windows only)
- No external dependencies beyond framework essentials

### Deliverables
- [x] Flask backend with basic routes
- [x] Vue.js frontend with file upload/selection UI
- [x] Log file parsing and display
- [x] Basic in-memory line buffering
- [x] Simple styling and navigation

### Constraints
- No configuration files
- No database
- No user management or authentication
- No error handling or logging systems
- No monitoring or performance tracking

**Target:** Proof of concept with working prototype

---

## Phase 1A: Basic Log Parsing and Highlighting
**Status:** Complete  
**Goal:** Prove that common log fields can be recognized and made easier to scan

### Deliverables
- [x] Hardcoded parser for the documented date, thread, level, class, database, and message layout
- [x] Parsed fields in the log-line API response
- [x] Color-coded standard log levels
- [x] Plain-text fallback for unmatched lines and stack traces
- [x] Parser and API contract tests

### Constraints
- No custom or configurable formats
- No search, filtering, sorting, or stack-trace grouping
- Preserve all Phase 1 buffering and upload behavior

**Specification:** [PHASE1A.md](./docs/specs/PHASE1A.md)

---

## Phase 1B: Basic Filtering and Search
**Status:** Complete  
**Goal:** Find relevant entries within the current buffered log view

### Deliverables
- [x] Date-time equality and inclusive range filters
- [x] Thread, log level, and class filters
- [x] Message search using literal text, wildcards, and regular expressions
- [x] Tree filters with sibling `OR` and child `AND` relationships
- [x] Apply/clear controls, result counts, and visible validation errors
- [x] Matching, Boolean composition, and viewer regression tests

### Constraints
- Search only the current 10,000-line buffer, without changing upload behavior
- Preserve source order, original line numbers, and Phase 1A rendering
- No configuration, persistence, saved filters, or full-file search

**Specification:** [PHASE1B.md](./docs/specs/PHASE1B.md)

---

## Phase 2: Basic Functionality
**Status:** Complete (verified on Windows, 2026-12-04)  
**Goal:** Add configurability and persistent data management

### Objectives
- Introduce configuration system
- Add lightweight data persistence
- Improve user experience with settings

### Deliverables
- [x] YAML configuration for multiple local log locations and regex file selectors
- [x] Expandable file sidebar with file sizes, refresh, and snapshot loading
- [x] Configured date/date-time/number rolls grouped beneath their log; gzip/tar.gz reading
- [x] SQLite-backed parser definitions and per-file/family format and buffer settings
- [x] Application state recovery through file/filter URLs and browser-local filter drafts
- [x] Shared saved filter trees with file, family, and global scopes
- [x] Global parser editor and preview, including transaction-ID parsing/filtering
- [x] Multiline entry filtering and live tailing of main local files
- [x] Basic error handling with visible failures and preservation of prior successful state
- [x] Backend, frontend, production build, browser, and actual process-restart checks

### Key Features
- Settings management UI and persistent named filters
- Bookmark restoration plus browser-local draft recovery
- SQLite stores settings and filter definitions, never log contents

**Target:** Verified single-user Windows application for local, loopback use.
This is not an authenticated or production-hardened network deployment.

**Implemented increments:** [PHASE2.md](./docs/specs/PHASE2.md) and
[PHASE2B.md](./docs/specs/PHASE2B.md). Local server-file viewing and live tailing
were brought forward from Phase 6; saved filters were brought forward from
Phase 5. State recovery is complete within the documented boundary: URLs select
configured files and saved filters, SQLite retains shared definitions/settings,
and localStorage retains browser-specific drafts. Upload contents and arbitrary
UI state are not persisted. No additional session-recovery system is required.
The [rolled-file extension](./docs/specs/ROLLED_FILES.md) adds compressed snapshots
and shared log-family preferences; [multiline filtering](./docs/specs/MULTILINE_ENTRIES.md)
keeps matching entries together within the retained buffer.

**Completion evidence and error-handling checklist:** [README verification](./README.md#phase-2-completion-record).
Log-file history is deferred until after Phase 3's user system, so history can
belong to a user rather than to the shared instance.

---

## Phase 3: User Management
**Status:** Planned  
**Goal:** Add multi-user support with access control

### Objectives
- Implement authentication system
- Add authorization framework
- Support multiple users

### Deliverables
- [ ] Config file-based user authentication
- [ ] User authorization rules
- [ ] Session management
- [ ] Role-based access control
- [ ] User activity tracking
- [ ] Multi-user UI separation
- [ ] User-specific settings and saved-filter ownership, including browser draft isolation

### Security Features
- Password hashing and storage
- Session tokens
- Access control lists
- Audit logging

**Target:** Multi-user capable system with basic security

### Follow-up after the Phase 3 user system
- [ ] Per-user log-file history: recently opened files, reopening, retention, and clearing

History is not a Phase 2 completion requirement. It depends on authenticated
identity and file authorization so reopening cannot bypass access rules.

---

## Phase 4: Cross-Platform Support (Future)
**Status:** Future  
**Goal:** Expand to Linux environments

### Deliverables
- [x] Linux compatibility testing (verified backend suite and real-symlink behavior on Linux, 2026-12-05)
- [ ] Cross-platform file path handling
- [ ] OS-specific optimizations
- [ ] Docker containerization
- [ ] Installation packages for both platforms

---

## Phase 5: Advanced Filtering & Search (Future)
**Status:** Future  
**Goal:** Search complete results efficiently, including large and growing files

### Deliverables
- [ ] Advanced query operators beyond Phase 1B's grouped `AND`/`OR` conditions
- [ ] Search the entire available result rather than only the configured retained buffer
- [ ] Incremental or server-side search for large results
- [x] Saved filter configurations (brought forward into Phase 2)
- [ ] Search history
- [ ] Export capabilities (CSV, JSON)

---

## Phase 6: Server Files and Distributed Sources (Completed / In Progress)
**Status:** Complete  
**Goal:** View files managed by the application and by other servers via lightweight remote agents

### Deliverables
- [x] Read configured local files from the application server (Phase 2 snapshot loading)
- [x] Follow main local files and update the browser in near real time (Phase 2)
- [x] Support files hosted on multiple remote servers via gRPC Pull model
- [x] Define a secure, lightweight, zero-dependency Go agent (`log-view-agent`) for Linux systemd and Windows Service Control Manager
- [x] Local-file rotation/truncation handling and live connection recovery (Phase 2)
- [x] Extend connectivity, TLS/token auth, path sanitization, rotation, and reconnection handling to remote sources

---

## Phase 7: Monitoring & Health (Future)
**Status:** Future  
**Goal:** Application health and performance monitoring

### Deliverables
- [ ] Health check endpoints
- [ ] Performance metrics dashboard
- [ ] Resource usage monitoring
- [ ] Alert system for critical events
- [ ] Application logging system

---

## Core Features by Phase

### Phase 1 MVP
- ✓ Log file viewer UI
- ✓ Basic file loading
- ✓ Line-by-line display

### Phase 1A
- ✓ Hardcoded field parsing
- ✓ Log level highlighting

### Phase 1B
- Date-time, thread, level, and class filters
- Literal, wildcard, and regex message search
- Tree-based `AND`/`OR` conditions

### Phase 2
- YAML log locations and regex selectors; file sidebar and snapshot loading
- SQLite parser definitions, per-file/family settings, and saved filter trees
- URL selection and browser-local draft recovery
- Live local tails and multiline entry filtering

### Phase 3 (Planned)
- User accounts
- Authentication
- Access control
- User-specific preferences and filter ownership

### Phase 4+ (Planned)
- Linux support
- Full-result search beyond the retained buffer
- Performance monitoring
- Large file optimization
- Remote server-side files
- Multi-server file sources with optional agents

---

## Non-Functional Requirements

### Performance
- Handle large log files efficiently (100MB+ without freezing)
- Real-time viewing of actively growing log files
- Near-real-time updates for files actively written on local or remote servers
- Search the entire result, including data beyond the initial display window
- Minimal memory footprint
- Responsive UI with <100ms response times

### Reliability
- Graceful error handling for malformed logs
- Application recovery from failures
- Data consistency in multi-user scenarios (Phase 3+)

### Maintainability
- Clean, modular code architecture
- Comprehensive logging for debugging
- Well-documented API and components

### Security
- Secure credential storage (Phase 3+)
- Session management best practices
- Input validation and sanitization
- CSRF protection

---

## Success Metrics

These are aspirational performance/availability targets, not measured results
or Phase 2 completion gates. Phase 2 is accepted against its functional contracts
and recorded checks. Full-result search benchmarks belong to Phase 5.

| Metric | Phase 1 | Phase 2 | Phase 3 |
|--------|---------|---------|---------|
| Load 10MB log file | <2s | <1s | <1s |
| Search entire file (1M lines) | N/A | Deferred to Phase 5 | Deferred to Phase 5 |
| Memory usage (MB) | <50 | <100 | <150 |
| Concurrent users | 1 | 1 | 10+ |
| Availability | 99% | 99.5% | 99.9% |

---

## Timeline (Estimated)

- **Phase 1 (MVP):** 2-3 weeks
- **Phase 2 (Basic):** 2-3 weeks
- **Phase 3 (Users):** 3-4 weeks
- **Phase 4+ (Future):** As resources allow

---

## Getting Started

See [PHASES.md](./docs/PHASES.md) for detailed phase breakdowns and [DESCRIPTION.md](./docs/DESCRIPTION.md) for full project description.
