---
name: phase-review
description: Close a Sprint Lab project phase — demonstrate what works with real commands and outputs, report measured limitations, update ROADMAP.md and CLAUDE.md, run portfolio-polish, then propose the next phase and switch back to plan mode. Use this whenever the items of the current phase in ROADMAP.md are done, or the user says the phase is finished ("on a fini la phase", "bilan", "on passe à la suite").
---

# Phase review

The user's working agreement is: deliver a phase, review it honestly, then re-plan before writing more
code. This skill makes the review concrete and keeps the project documents in sync.

## Steps
1. **Check completeness:** compare ROADMAP.md items of the phase with the repo; list anything not done or done differently.
2. **Demonstrate:** run the main commands of the phase on real data (e.g. `uv run sprintlab analyze <video>`), show outputs (metrics table, advice list, screenshots). CI must be green on `main`.
3. **Measured limits:** report numbers, not impressions — benchmark results, event timing errors, failure cases found (with the clip/frame), test coverage of `metrics/` and `events/`.
4. **Update docs:** tick/adjust ROADMAP.md (move unfinished items explicitly), record new conventions and decisions in CLAUDE.md, write missing ADRs (`decision-record`).
5. **Run `portfolio-polish`.**
6. **Propose the next phase:** goals, scope, open questions (≤ 4, multiple choice with a recommendation), risks. Then enter plan mode — do not start coding the next phase before the user validates the plan.

## Report format (in French, to the user)
```
## Bilan Phase N
### Ce qui marche (démontré)
### Limites constatées (mesurées)
### Écarts par rapport au plan
### Proposition pour la Phase N+1
```

## Done when
- The report is delivered, ROADMAP.md and CLAUDE.md are up to date, README is polished, and plan mode is active for the next phase.
