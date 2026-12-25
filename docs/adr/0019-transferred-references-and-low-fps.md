# 0019 — Borrowed references weigh less; short times are not advised below 50 fps

- **Status:** Accepted (amends the ranking formula of [0007](0007-comparison-and-advice.md))
- **Date:** 2026-12-15

## Context
The first real session (2026-12-06, two three-point starts filmed at 30 fps) produced consistent advice,
but every ranked item came from a **block-start** reference (Walker 2021): a borrowed reference ranked
exactly like a native one, although part of the gap is the start type itself. Contact and flight times
(~0.1 s, three frames at 30 fps) were raised as advice with z up to 6.5, which the frame rate alone can
explain. No study quantifies how block-start kinematics transfer to a three-point start.

## Options
| Borrowed references | Effect on a three-point start |
|---|---|
| Unchanged (ADR 0007) | Advice dominated by block-start norms |
| **Priority × 0.5** | Still shown and ranked, below native items of similar size; factor visible in the calculation |
| × 0.75 | Barely changes the order |
| Informative section, not ranked | Almost no ranked advice left for a three-point start today |

| Short times below 50 fps | |
|---|---|
| Warning only | Still advised with misleading z |
| **Confidence 0.25 for contact / flight times** | Below `MIN_CONFIDENCE` (0.3): shown and compared, never advised |
| Also push times | Pushes span 5–8 frames at 30 fps: kept at their usual confidence |

## Decision
- `priority = min(|z|, 3) × importance × confidence × transfer`, `transfer = 1` when the reference's
  start types include the clip's, else `TRANSFER_WEIGHT = 0.5` (judgement-based). The confidence and
  the significance test are unchanged: the transfer lowers the rank, not the trust in the measurement.
- Contact and flight times measured below `MIN_TIMING_FPS = 50` get confidence `0.25` and a note asking
  for 60 fps.

## Consequences
- `Advice.transfer_weight` in the report, API schema, HTML report, CLI table and web cards (badge
  "reference from another start" and the factor in the formula).
- `MIN_CONFIDENCE` is also the bar for the session variability and the elite video profile, so these
  low-fps times are left out there too: their spread at 30 fps is mostly frame quantisation, and a
  30 fps clip must not feed the elite profile. The session summary says which values it left out.
- With the first three-point references (Dallaire 2023 set knees), those metrics are native and keep
  full weight.
- The 0.5 factor should be revisited if a study compares block and three-point kinematics (Lin 2025).
