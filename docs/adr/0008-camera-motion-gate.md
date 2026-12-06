# 0008 — Fixed-camera check (camera-motion gate)

- **Status:** Partially superseded by [0017](0017-camera-stabilisation.md) (drift measure and gate)
- **Date:** 2026-11-29

## Context
Every event and distance in Sprint Lab assumes a **fixed camera** (ADR 0002): body motion is read
as keypoint motion in the image. The first real clip was filmed hand-held from 2–3 m by a person
who panned to follow the athlete. The camera drifted ≈ 100 px/s during the set position, so the
whole body appeared to move: detection reported "set position held 0.03 s" for a set actually held
≈ 0.8 s (checked frame by frame: joint angles constant to ±2°, background shifted by the same amount
as every body part). The inconclusive verdict was right; its reason was misleading.

## Options
| Option | For | Against |
|---|---|---|
| Phase correlation on the frame, athlete masked | one FFT per frame, sub-pixel | the masked box sits at the same place in both frames and pulls the peak to zero shift |
| Phase correlation on a band above the athlete | no mask needed | the band holds the athlete when filmed close or upright; sky can be featureless |
| **Background corners (Shi-Tomasi) + pyramidal Lucas-Kanade, median flow, athlete box masked** ✅ | sub-pixel, robust to other runners and bad tracks (median), standard | needs some background texture (otherwise reported as unverified) |
| Compensate the motion and analyse anyway | saves hand-held clips | on the real clip only the set position was recoverable (registration fails while the camera follows the athlete); planned for TV clips in Phase 3 |

## Decision
After pose estimation and before event detection, `sprintlab.quality.camera_motion` tracks
background corners between consecutive frames (frames downscaled to 480 px wide, athlete box +25 %
margin masked) over the frames where the athlete is detected. Frame-to-frame median shifts are
accumulated; the **peak-to-peak drift** is expressed in athlete body heights.
- drift > **0.03 h** → **inconclusive**, reason `camera_moved` ("film from a fixed tripod");
  the set-position noise band of event detection is 0.01 h, so a smaller drift cannot fake a start.
- fewer than 50 % of frames measurable (featureless background) → warning `camera_unverified`.

## Consequences
- Hand-held clips get the actionable reason instead of a misleading event message.
- Measured on the real clip: 1304 px (2.08 h) in 3.3 s, 100 % of frames measurable, 2 s on a laptop.
- Synthetic tests: fixed camera with a running athlete (< 2 px), 3 px/frame pan (±5 %), slow drift
  under the threshold, featureless background, and an athlete filling the frame (mask required).
- Thresholds are not yet validated on real tripod clips (wind, someone touching the phone at the
  end): to check on the first protocol session.
