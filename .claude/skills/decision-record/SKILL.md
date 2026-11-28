---
name: decision-record
description: Write a short Architecture Decision Record in docs/adr/ for any structural choice in Sprint Lab — pose model, 2D vs 3D, filtering method, calibration approach, storage format, UI stack, ranking formula, dependency or hosting choice — or supersede an existing one. Use this whenever a choice between options is made or reversed, even mid-feature, so the reasoning is recorded for future sessions and for recruiters reading the repo.
---

# Decision record (ADR)

ADRs let a future reader (the user, a recruiter, a later Claude session) understand *why* the project is
the way it is without digging through chat history. Keep them short: one page maximum.

## Steps
1. Next number: highest `docs/adr/NNNN-*.md` + 1, zero-padded to 4 digits. Slug in kebab-case.
2. Write `docs/adr/NNNN-<slug>.md`:
```markdown
# NNNN — <Title>

- **Status:** Proposed | Accepted | Superseded by [NNNN](...)
- **Date:** YYYY-MM-DD

## Context
<the problem and constraints, 3–6 lines; include measured facts if available>

## Options
<2–3 options with their trade-offs; a table works well>

## Decision
<the choice and the main reason>

## Consequences
<what this implies for code, limits, follow-ups>
```
3. If it replaces an older ADR, set the old one's status to `Superseded by [NNNN](...)` — never delete ADRs.
4. Add the row to `docs/adr/README.md` and the one-line summary to the "Decisions" section of `CLAUDE.md`.

## Done when
- ADR file, index row and CLAUDE.md line exist and agree with each other.
