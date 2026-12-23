# 0006 — Event detection for block starts

- **Status:** Accepted; launch rule amended by [0018](0018-start-anchored-on-the-sprint.md), step numbering by [0020](0020-spike-test-and-step-numbering.md)
- **Date:** 2026-11-29

## Context
Phase metrics need the set position, first movement, rear/front foot leaving the blocks and the
touchdown/toe-off of the first steps, with sub-frame timing at 60 fps and an honest uncertainty.
No force plate: everything comes from 2D keypoints, plus the audio track for the start signal.

## Options and evidence (synthetic benchmark, docs/benchmarks/events-synthetic.md)
| Question | Tried | Kept |
|---|---|---|
| Onset timing | threshold crossing; broken-stick fit `b + c·(t−t0)²` on displacement norm | **fit `b + c·(t−t0)^p`, p ∈ {1, 1.5, 2}, on the *signed* displacement along the motion direction** — the norm rectifies noise (biased), a fixed p=2 mis-fits feet that leave the block with a finite velocity (foot-off bias −14 → −3 ms) |
| Signal for onsets | filtered keypoints | **unfiltered** (outliers removed, gaps filled): zero-lag filtering spreads an onset backwards in time |
| First-movement signal | hips + shoulders | **mean of all non-foot keypoints**: averaging ~20 points cuts noise ~4.5× (sd 25 → 16 ms) |
| Contacts | foot height only; foot speed only | **toe speed < 1 body height/s on a toe height near a ground line fitted on the clip** (tolerates a tilted camera); sub-frame crossings |
| Start signal | none | **audio clap onset** (envelope > median + 8 MAD) in the second before the first movement, with a reaction-time plausibility check |

**Hardening after code review** (the first version was only tested on an idealised generator):
- body motion = mean of *per-keypoint* displacements (a keypoint dropping out no longer shifts it);
- foot-off on the **toe**, not toe+heel (the heel lifts during the push);
- stance candidates must start/end at genuine speed crossings, be away from the block position,
  and lie on a **robust** ground line (iterative outlier removal; horizontal line below 3 points);
- contacts must alternate sides: a hidden contact stops the numbering with a warning instead of
  shifting every later step;
- stature from the segment chain ankle→knee→hip→shoulder→head (Winter proportions) instead of the
  bounding box, which under-estimated it by ~11 % in the crouched start;
- uncertainties keyed by frame rate; benchmark and tests run on a **realistic** generator (dropouts,
  heel lift, raised pedals, posture-dependent box, optional hidden contact).

## Decision
As in the "Kept" column. Thresholds are in body heights (scale-free). Each event stores an
uncertainty = |bias| + sd of the 60 fps synthetic benchmark, at least half a frame.

## Consequences
- `sprintlab events` writes `<clip>.events.json`; overlays show the current phase for visual checks.
- The first movement is noise-limited (±26 ms): push time carries ~±7 %. Contacts are within a frame.
- Synthetic errors are a lower bound; real-video errors will be measured against hand-labelled events
  and the stored uncertainties updated.
