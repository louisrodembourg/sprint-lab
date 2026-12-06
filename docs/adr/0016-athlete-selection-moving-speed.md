# 0016 — Athlete selection: limb speed while moving

- **Status:** Accepted
- **Date:** 2026-12-05

## Context
`select_athlete` keeps the track with the best score = presence × height × limb motion × confidence ×
border penalty. Limb motion was the **median** per-frame keypoint displacement / body height. A sprinter
holds the set position for most of a clip, so their median is near zero: on a real 20 s three-point
start (30 fps) a runner crossing the image for 1.7 s won (score 2392 vs 2215 for the athlete) and the
whole analysis ran on the wrong person. A 90th percentile fixes that clip but still fails when the
athlete moves in < 10 % of their frames (long hold, early exit from the frame, worse at 240 fps) and
counts frequent one-frame spikes (left/right swaps, bad links) as motion.

## Options
| Option | Long hold (< 10 % moving) | Isolated spikes | Frame rate |
|---|---|---|---|
| Median per-frame displacement (old) | fails | robust | per-frame, depends on fps |
| 90th percentile per-frame displacement | fails | counted when ≥ 10 % of frames | per-frame, depends on fps |
| Mean of the top-k frames | depends on k vs track length | counted | per-frame |
| **Median speed over continuous movements** ✅ | independent of the hold | ignored | speed in body heights/s |

## Decision
Limb motion = median keypoint speed (body heights per second, confident keypoints only) over the samples
that belong to a **continuous** movement: keypoints are compared `MOTION_LAG_S` = 0.1 s apart (per-frame
jitter does not shrink with the frame rate), a sample moves above `MOVING_SPEED_H` = 0.5 h/s (still-athlete
jitter ≈ 0.1 h/s, sprint > 2 h/s), and only uninterrupted runs of at least `MIN_MOVING_S` = 0.3 s count.
A run is broken wherever samples are missing (detection dropout, no confident keypoint). An artefact
of any length gives at most 2 × the lag of high speed (entering and leaving it), under 0.3 s.
The hold duration no longer matters; presence still rewards the athlete visible for the whole clip.
**Stitched chains are scored**, not single tracks (seeds: the 10 longest × largest and the 10 best
tracks): a dropout at block exit otherwise leaves a still fragment and short moving ones, none of
which shows movement alone. Frame times are the decoded PTS in **real** seconds (`run_pose` applies
the slow-motion `time_scale`); times that do not match the frames raise, unordered ones fall back
to frame spacing.

## Consequences
- Real clips: athlete 894 336 vs 70 351 for the passing runner (IMG_6520), 560 530 vs 77 973 (IMG_6519).
- Regression tests: 5 % / 7.5 % / 15 % moving at 30 fps, 7.5 % at 240 fps, a 1.5× taller spectator
  walking 2.7 s, a static spectator with a keypoint spike every 8 frames. The median fails 5 of them,
  the 90th percentile 4. Review follow-ups: an 8-frame left/right swap is not movement, two short
  movements around a dropout are not joined, an athlete split at block exit wins as a chain, slow
  motion is scored in real time.
- Limit: a tall spectator present all clip who moves fast for ≥ 0.3 s (e.g. jogging) can still compete;
  thresholds are tuned on synthetic data and two real clips, to be revisited with more footage.
