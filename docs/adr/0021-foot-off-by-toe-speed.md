# 0021 — Foot-off found by the toe speed, not by the onset of its displacement

- **Status:** Accepted (amends 0006, onset timing of the feet)
- **Date:** 2026-12-25

## Context
On the first two 240 fps starts of the author (three-point and two-hand starts, no blocks), checked
frame by frame, both feet were reported leaving the ground 30–90 ms too early. The first flight read
110 and 136 ms instead of about 20 and 65 ms, and became the second-ranked cue: a false one. Contacts 1–4
were right.

The foot-off was the *onset* of the toe point's displacement (broken-stick fit, ADR 0006). During the
push the shoe is loaded, then rolls on its tip: the toe point drifts by 2–5 % of stature while the foot
is still on the ground, against about 1 % in the later contacts. The synthetic benchmark kept the toe
perfectly still, so it could not show the error.

## Options considered
| Option | Verdict |
|---|---|
| Keep the onset fit, larger displacement before it | The fit still starts at the drift |
| Onset of the vertical displacement only | The drift is vertical too |
| **Toe speed crossing 1 h/s**, the last time before the toe is clearly away (0.15 h) | Kept: the rule already used for the toe-off of contacts 1–4 |

## Decision
- `rear_foot_off` and `front_foot_off` are the last upward crossing of `STANCE_SPEED` before the toe is
  0.15 h (was 0.06 h, within reach of the drift) from its set position. The first movement keeps the
  onset fit.
- When the toe never reaches that speed (slow motion of unknown capture rate, used for posture only),
  the former onset fit is the fallback, with a warning that push times are not reliable.
- The benchmark adds a drift of 0–5 % of stature, in a random direction, to every simulated push.

## Consequences
- Test seeds (100 starts, drift included), largest error: 337 → 9 ms at 60 fps, 317 → 10 ms at 30 fps;
  contacts found 376 → 400 of 400 at 60 fps ([benchmark](../benchmarks/events-synthetic.md)).
- On the two real starts the four foot-offs are within one or two frames (≤ 9 ms) of the frames read by
  eye. The eye reading was made by one reader and is not a labelled benchmark.
- Push times get longer (block time +38 to +88 ms on the four real starts) and the first flight shorter
  (−38 to −88 ms): earlier reports must be recomputed before they are compared.
- `EVENT_UNCERTAINTY_S` is unchanged: the benchmark would lower it, real labelled videos are still
  missing.
