---
name: user-documentation
description: Automatically keep user-facing documentation, manuals, and guides updated when modifying features, UI, or configuration.
---

# User documentation

Use this skill whenever modifying or introducing user-facing features, UI controls, configuration settings, API routes, or operational workflows. This ensures documentation is kept synchronized proactively without requiring explicit prompts.

## Core Directives

1. **Proactive Documentation Assessment**:
   - Evaluate the user-facing impact of every feature addition, modification, or bug fix before concluding tasks.
   - Never wait for explicit prompts to update documentation when functional or operational behavior changes.

2. **Document Synchronization Scope**:
   - Update `USER_GUIDE.md` whenever changing UI components, search and filtering workflows, log parsing options, live tailing behavior, authentication methods, or remote agent setups.
   - Update `README.md` when altering installation procedures, system requirements, top-level architecture, or general feature sets.
   - Update `DEVELOPER_GUIDE.md` or `AGENTS.md` when updating build commands, test suites, developer workflows, or architectural invariants.

3. **Content and Structural Quality**:
   - Keep parameter names, environment variables, configuration keys, and CLI flags strictly consistent with actual implementation.
   - Maintain the Table of Contents in `USER_GUIDE.md`, adding, removing, or updating anchors to match modified headings.
   - Provide concrete, clear examples and step-by-step instructions for newly introduced workflows.
