# 0022 — High-speed clips: find the start first, then read only the start in full

- **Status:** Accepted (amends 0018, distance that ends the settling)
- **Date:** 2026-12-30

## Context
Pose estimation runs at about 4 frames/s on the M3 Pro (ADR 0001). An 18 s clip at 240 fps holds
4,342 frames: 18 minutes, of which 14 s of the clip show the athlete waiting on one knee. Everything
that is measured happens in less than 3 s.

## Options considered
| Option | Verdict |
|---|---|
| Ask the user to trim the clip | Free, but forgotten; still advised |
| Detector on 1 frame out of 8, pose on all | Faster still, but the boxes, so the keypoints, change: to be benchmarked |
| GPU / Neural Engine | Rejected in ADR 0001 (keypoints up to 583 px off); to be retested |
| **Two passes: ~30 fps on the clip, every frame of the start** | Kept: same keypoints on every measured frame |

## Decision
- Clips captured at 100 real frames per second or more are read at about 30 fps, the slowest rate the
  event detection is benchmarked at. The start found there gives the window: from 0.5 s before the set
  (at most 2 s before the front foot-off) to 0.3 s after the fourth toe-off.
- Every frame of the window is detected. No start found: the whole clip is, as before.
- Outside the window, detections are joined by straight lines **for display only**. The window is stored
  with the keypoints (`measured_frames`) and every measurement goes through `PoseSequence.measured()`.
- `SETTLED_DISTANCE` goes from 0.15 to 0.10 h. Comparing both readings showed that the set position
  depended on what came before it: kneeling hips are only 0.11–0.14 h below the set, so the kneeling
  wait could be taken for the set. Over 15 cuts and frame rates of each 240 fps clip, the first movement
  agreed in 8 and 9 cases before, in 15 and 15 after. Any value from 0.06 to 0.12 gives the same answer.

## Consequences
Two real clips, same code, full reading against two passes:

| | IMG_6668 | IMG_6670 |
|---|---|---|
| frames detected | 4342 → 1140 | 1927 → 841 |
| pose estimation | about 18 min → 4 min 56 s | not timed → 3 min 12 s |
| largest keypoint difference in the window | 0.0 px | 0.0 px |
| largest change of a contact or flight time | 1.9 ms | 2.1 ms |
| largest change of a push or block time | 9.2 ms | 2.2 ms |
| largest change of a joint angle or thigh separation | 0.9° | 0.4° |
| largest change of a segment inclination | 1.0° | 0.8° |
| cues | same, two minor ones swap ranks | same, minor ones swap ranks |

- The inclinations shift together, by about the same amount: the keypoints are registered to the first
  measured frame, now 0.5–2 s before the start instead of the first frame of the clip, and this tripod
  turned by about 1° in between. Neither frame is known to be level. The shift exceeds the stated
  uncertainty of some inclinations (0.4–0.9°), which does not include the camera's tilt.
- Camera motion is now judged on the start only: a tripod knocked before it no longer matters.
- A set held longer than about 1.5 s is reported shorter.
- `sprintlab pose --every-frame` reads everything, for benchmarks.
