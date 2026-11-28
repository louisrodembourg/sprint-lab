---
name: portfolio-polish
description: Bring Sprint Lab's README and public-facing material up to portfolio standard at the end of a phase — demo GIF with skeleton overlay, architecture diagram, benchmark results, known limitations, run instructions, badges. Use this at every phase end (it is called by phase-review), before sharing the repo with a recruiter, or whenever the user asks to make the project "présentable".
---

# Portfolio polish

A recruiter spends about two minutes on a README. In that time they should see what the tool does (GIF),
that it is engineered seriously (architecture, CI, tests), and that it is evaluated honestly (benchmarks,
limitations). This skill keeps the README truthful to the current state of the project.

## Steps
1. **Hero:** one-sentence pitch + demo GIF (`docs/assets/demo.gif`, < 5 MB) showing the skeleton overlay and, from Phase 2, the side-by-side comparison. Generate it from the user's own video or from keypoints rendered on a neutral background — never from elite footage.
2. **What it does:** 4–6 bullets, current features only (no roadmap promises in this section).
3. **Architecture:** a Mermaid diagram (video → pose → signal → calibration → events/phases → metrics → comparison → advice → API/UI) kept in sync with `src/sprintlab/`.
4. **Results:** copy the headline numbers from `docs/benchmarks/README.md` (pose PCK per joint, event timing error in ms) with links to the full tables.
5. **Limitations:** measured, specific (e.g. "contact time ±17 ms at 60 fps", "far-side ankle error X px"), plus scope limits.
6. **Quickstart:** exact commands; test them from a fresh clone (`git clone` into a temp dir, `uv sync`, run) — a README whose commands fail is worse than none.
7. **Badges:** CI status, coverage, licence, Python version. Links: ADRs, ROADMAP, demo (Phase 4).

## Done when
- Every command in the README ran successfully from a fresh clone, all links resolve, the GIF renders on GitHub, and numbers match the benchmark files.
