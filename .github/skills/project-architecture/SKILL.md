---
name: project-architecture
description: Apply this repository's source layout and code organization conventions.
---

# Project architecture

Use this skill whenever adding or moving application code.

## Source layout

- Keep runtime source under `src/`; do not add application modules at the
  repository root.
- Put the installable Flask package in `src/log_view_web/`.
- Put Vue and Vite code in `src/frontend/`, with reusable UI in
  `src/frontend/src/components/`.
- Put Python tests in `tests/`, mirroring backend behavior by module or route.
- Keep specifications in `docs/specs/` and general project documentation in
  `docs/`.

## Boundaries

- Keep HTTP handling in `routes.py` and file-reading behavior in
  `log_reader.py`.
- Use the Flask application factory in `log_view_web.create_app`; avoid global
  application instances in library modules.
- Keep presentation and browser state in Vue components. API responses must
  remain framework-neutral JSON.
- Add abstractions only when current behavior needs them. Do not pre-build
  future roadmap phases.

## Conventions

- Use Python type hints and immutable data objects for values crossing module
  boundaries.
- Keep Vue components focused on one responsibility and use emitted events for
  parent-owned state.
- Add targeted tests for behavior and API contracts.
- Update `README.md` when development commands or top-level structure changes.

