---
name: phase-development
description: Implement roadmap phases without crossing their specification boundary.
---

# Phase-oriented development

Use this skill before implementing a feature described by a phase
specification.

1. Read the applicable file in `docs/specs/` and treat its acceptance criteria
   as the implementation boundary.
2. Map every functional requirement to backend, frontend, and test changes
   before editing.
3. Keep behavior intentionally hardcoded when the phase excludes
   configuration.
4. Do not pull features forward from later phases, even if they appear in
   `ROADMAP.md` or `docs/DESCRIPTION.md`.
5. Verify the backend test suite and production frontend build on Windows.
6. Exercise the Flask entry point and the phase's primary API contract.

## Phase 1 invariants

- `POST /api/log` uses multipart field `file`.
- Text is UTF-8 with optional BOM.
- Only the first 10,000 lines are retained; all lines are counted.
- A new successful upload replaces the process-local current view.
- No database, configuration, authentication, logging, monitoring, search, or
  filtering is introduced.

## Phase 1A invariants

- Parse only the hardcoded format documented in `docs/specs/PHASE1A.md`.
- Preserve original line text and use `parsed: null` for unmatched lines.
- Keep parser logic separate from file reading and HTTP handling.
- Color only the level field; do not infer severity from message content.
- Do not add format configuration, search, filtering, or stack-trace grouping.
