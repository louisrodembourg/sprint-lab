# 0015 — Calibration cascade, 2D centre of mass and distance metrics

- **Status:** Accepted
- **Date:** 2026-12-02

## Context
Angles and times need no scale; step lengths, foot-to-CM distances and the CM speed at block exit
do. The capture protocol puts cones on the near lane line at 0 / 2 / 5 / 10 m, but the athlete runs
about half a lane further from the camera, so a scale read on the cone line is too small for the
athlete. A centre of mass needs segment parameters from a source read in the text.

## Options
| Concern | Chosen | Rejected (why) |
|---|---|---|
| Finding the cones | **clicked by the user** on one frame of the clip page, once per session (fixed camera) | automatic colour detection (other cones, lighting, track colour: fragile; may come later as a suggestion) |
| Scale model | **1D least squares along the cone line** (pixel distance vs metres), residual reported; **depth correction × (D + offset) / D** with D = camera-to-cone-line distance (pinhole camera perpendicular to the lane), offset = half a 1.22 m lane by default | full homography (needs points off the line; cones are on one line); no depth correction (systematic ~8 % error at 8 m) |
| Uncertainty | fit residual / span ⊕ depth terms (±0.20 m on the athlete's line and on D — judgement); without D: offset / 8 m as a bias; anthropometric ≥ 10 % (judgement: joint centres vs taped landmarks) | a single fixed % for every method |
| Fallback | **athlete profile**: taped thigh + shank over their pixel length in the set position, leg chosen by the shank / thigh ratio closest to de Leva's (Table 4) | stature (the athlete is never upright in a start clip); track markings (not implemented yet) |
| Centre of mass | **de Leva 1996, J Biomech 29(9):1223–1230, Table 4** (read in the paper): segment masses and CM positions, males / females; head vertex → cervicale, trunk mid-shoulder → mid-hip, shank KJC → AJC (alternative endpoints rows); hand mass at the wrist (no hand keypoint); missing segments renormalised, CM refused below 85 % of the mass | Clauser / Dempster cadaver data (older cadavers; de Leva reports larger CM errors for athletes) |
| Distances | **metres** (need a scale) **and ratios** to thigh + shank in pixels (set position), which need no calibration | metres only (nothing without cones) |

## Decision
`sprintlab.geometry.calibration` (`from_cones`, `from_anthropometry`), `sprintlab.geometry.com`
(`body_com`), metrics in `sprintlab.metrics.spatial`: `step_length_1..4` (+ `_ratio`),
`touchdown_distance_1..2` (+ `_ratio`, positive = foot ahead of the CM), `com_speed_front_foot_off`
(m/s, straight-line fit over ±40 ms). Metres-only metrics are `needs_scale`: without a scale they
are not counted as missing in the inconclusive gate. The API stores the cones per session
(`PUT /api/sessions/{id}/calibration`) and re-queues the session's clips, reusing their keypoints;
the CLI takes `--cones cones.json` and reads `data/athlete.yaml` when present.

## Consequences
- No published norm for these metrics yet: they are shown, never ranked (`norm: none`).
- The "best start" of ADR 0014 can now use the CM speed at block exit, once validated on a real
  session.
- Lens distortion and a camera not perpendicular to the lane are not modelled: the residual of a
  ≥ 3-cone fit is the check, shown to the user.
