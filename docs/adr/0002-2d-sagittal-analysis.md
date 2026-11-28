# 0002 — 2D sagittal analysis, no monocular 3D in the MVP

- **Status:** Accepted
- **Date:** 2026-11-28

## Context
The user films with one fixed phone, side view. Sprint start mechanics of interest (knee, hip, trunk,
shin angles; step length; foot placement) are predominantly sagittal-plane quantities.

## Options
1. **2D sagittal** — angles measured directly in the image plane after orientation normalisation.
2. **Monocular 3D lifting** (e.g. MotionBERT-style) — gives depth, but adds model error on an
   out-of-distribution movement with no ground truth to validate it.
3. **Multi-camera 3D** (triangulation, e.g. Pose2Sim) — most accurate, but needs 2+ synchronised phones.

## Decision
Option 1 for the MVP. Option 3 is kept as a Phase 4 extension; option 2 only if a validated gain is shown.

## Consequences
- Quality checks must estimate how far the view is from a true profile and lower confidence accordingly.
- Out-of-plane quantities (e.g. knee valgus, pelvis rotation) are out of scope.
- Elite clips that are not near-lateral are restricted to posture metrics or rejected.
