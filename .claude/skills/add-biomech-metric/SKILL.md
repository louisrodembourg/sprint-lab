---
name: add-biomech-metric
description: Add a new biomechanical metric to Sprint Lab (joint angle, trunk/shin inclination, contact or flight time, step length/frequency, foot-to-CoM distance, block-exit velocity, etc.). Use this whenever a metric is created, renamed, or its formula changes, even if the user just says "compute X" or "on pourrait mesurer Y" — every metric must ship with a definition, a norm source (or an explicit "no norm"), an uncertainty, a synthetic unit test and a doc page.
---

# Add a biomechanical metric

Sprint Lab's credibility rests on one rule: **no metric without a source and a test.** A number shown to
an athlete that nobody can trace or verify is worse than no number. This skill walks through the steps
that make a metric trustworthy.

## 1. Write the metric card (before coding)
Fill this in and show it to the user if anything is ambiguous:
- `id` (snake_case, e.g. `front_knee_angle_set`), human name (EN + FR for the UI)
- **Phase:** `set` | `block_exit` | `step_1..4` | (later) `acceleration`, `max_velocity`
- **Definition and formula** — which keypoints (Halpe26 names), which frame or event (e.g. "at touchdown of step 1"), sign convention, reference frame (sagittal: x = running direction, y = up)
- **Unit** (deg, s, m) and the normalised variant if it is a distance (÷ leg length or height)
- **Sensitivity:** view-angle (how wrong does it get 15° off profile?), frame rate (at 60 fps, one frame = 16.7 ms — compare with the effect size), calibration tier needed
- **Uncertainty model:** how the metric's ± is derived (keypoint confidence, event timing uncertainty, calibration tier)

## 2. Check the norm
Look in `norms/*.yaml` for an elite reference for this metric and phase.
- Found → reference its `norm_id`.
- Not found but a paper is known → run the `add-literature-norm` skill first.
- None exists → set `norm: none` explicitly; the metric can be displayed but never drives a ranked cue.

## 3. Implement
- Add a function in `src/sprintlab/metrics/<phase>.py` and register it in the metric registry (decorator) so the pipeline, docs and UI pick it up automatically.
- Return a `MetricValue` (value, unit, uncertainty, confidence, side, frame/event refs) — never a bare float.
- Handle missing keypoints and the far-side limb explicitly (lower confidence or `None` with a reason), never silently fall back.
- Pure functions over the keypoint arrays: no I/O, no globals. Typed (mypy strict).

## 4. Test on a synthetic case
In `tests/metrics/test_<phase>.py`:
- Build a synthetic skeleton (helpers in `tests/synthetic.py`) with a **known** answer (e.g. knee at exactly 90°, contact of exactly 12 frames at 60 fps).
- Cover: the nominal case, mirrored camera side (athlete running right→left), a missing keypoint, and a tolerance check for the uncertainty.
- Use `pytest.approx` with an explicit tolerance and explain the tolerance in a comment.

## 5. Document
Create `docs/metrics/<id>.md` from the metric card (definition, formula, figure/diagram if useful, norm source, limits) and add a row in `docs/metrics/README.md`.

## Done when
- `uv run ruff check . && uv run mypy && uv run pytest` all pass.
- The metric has a doc page, a norm reference or explicit `norm: none`, and at least the four test cases above.
