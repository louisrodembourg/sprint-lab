# 0018 — Start detection anchored on the sprint

- **Status:** Accepted (amends the launch rule of [0006](0006-event-detection.md))
- **Date:** 2026-12-06

## Context
The launch (the hips clearly leaving the set position) was the first frame where the mid-hip is
0.25 body heights ahead of its position in the **clip's first 0.2 s**, and the set position the
stillest window from frame 0 to the launch. Both assume the clip starts in the set position. On a
real clip (IMG_6520, once the tripod motion was stabilised, ADR 0017) the athlete stands still
0–2 s, walks to the line, kneels, rises into the set and starts at 18.7 s: walking became the
"launch" (rear foot leaving after the front foot → inconclusive `implausible_events`). The camera
shake had hidden it; any fixed-camera clip where the athlete walks into position fails the same way.

## Options
| Option | For | Against |
|---|---|---|
| Ask the user to trim the clip | no code | error-prone, the app takes raw phone clips |
| Posture rule (set = hips low) | direct | needs a hip-height threshold with no published source, differs blocks / three-point |
| Anchor on the sprint, search after the last *fast* movement (> 0.5 h/s) before it | simple | first version of this ADR, rejected in review and on IMG_6520: athletes reposition slowly (0.2–0.36 h/s there); speeds of a small, noisy athlete over 0.1 s read 0.45 h/s while still |
| **Anchor on the sprint, search after the hips were last *away* from the set** ✅ | distances do not depend on walking speed or jitter | a clip with two starts keeps only the fastest one |

## Decision
`events.detect._settled_region` works on the **cleaned** mid-hip track, speeds over 0.25 s
(`SPEED_LAG_S`: the jitter of a 150 px athlete averages out). Every stretch must last
≥ 0.15 s (`MIN_RUN_S`): a detection spike or a jump to another person is never a sprint, a set or
a stay elsewhere.
- **Sprint**: the sustained forward run above 1.0 h/s with the fastest median (walking ≈ 0.3–0.8
  h/s, first steps > 2 h/s).
- **Set**: the last sustained still run (< 0.2 h/s) before it; its hips are the launch reference
  (not where the athlete knelt or stood up).
- **Search starts** after the last sustained stretch where the hips were > 0.15 h (0.10 h since [ADR 0022](0022-two-pass-pose.md)) from the set
  (standing, walking in, kneeling). The launch, the stillest window and its backward extension are
  searched from there.
- Fallbacks, all with a warning in the report: no sprint (e.g. a slow motion analysed in video
  time), no still run before it, or a hold too short to fit the stillest window → the whole clip,
  as before. A clip that begins in the set has nothing "away": unchanged (ADR 0006).

## Consequences
- Synthetic benchmark (`sprintlab bench-events`, 30 and 60 fps): identical results.
- New tests (tests/events): a start preceded by standing and walking in at 0.6 h/s, with a
  standing pause, at 0.3 h/s; a 150 px athlete with 4 px jitter; a one-frame 0.35 h detection jump;
  a one-frame spike during the set; a 0.35 s hold after walking; hips creeping 0.12 h into the set;
  no sprint → warning. Four of them fail on the speed-threshold version.
- Real clips: IMG_6520 inconclusive → ok, first movement 18.67 s (the stabilisation prototype's
  manual analysis gave 18.665 s), search from 13.8 s; IMG_6519 unchanged (11.91 s).
- Known, not addressed: a one-frame keypoint jump below the spike threshold (0.06 h < 0.15 h)
  within 0.35 s before the start biases the onset fit (it did before this ADR too).
- Limit: thresholds tuned on synthetic data and two real clips.
