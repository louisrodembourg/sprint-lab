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
| **Anchor on the sprint: search the set after the last purposeful movement before it** ✅ | uses the one unmistakable event of the clip; no posture threshold | a clip with two starts keeps only the fastest one |

## Decision
Hip forward and 2D speeds are measured over 0.1 s (`SPEED_LAG_S`, as in the athlete selection,
ADR 0016). The sprint is the hips' fastest forward motion; below 1.0 h/s there is no sprint
(walking ≈ 0.6–0.8 h/s, first steps > 2 h/s) to anchor on, and the whole clip is searched as before
(a slow motion analysed in video time stays usable for angles, ADR 0012). Going back from the sprint: the last *still* frame
(2D hip speed < 0.2 h/s, the set), then the last *active* frame before it (> 0.5 h/s: walking,
jogging, kneeling down fast). The region after that movement is where the launch reference, the
stillest set window and its backward extension are searched. A clip that begins in the set
position has no earlier movement: region = frame 0, the previous behaviour.

## Consequences
- Synthetic benchmark (`sprintlab bench-events`, 30 and 60 fps): identical results.
- New tests: a synthetic start preceded by standing still and walking in, with and without a
  standing pause on the way: first movement and contacts within the usual tolerances (the old rule
  fails both).
- Real clips: IMG_6520 inconclusive → ok, first movement 18.67 s (the stabilisation prototype's
  manual analysis gave 18.665 s), set from 18.13 s (after rising from the knee); IMG_6519 unchanged.
- Limit: thresholds in h/s tuned on synthetic data and two real clips.
