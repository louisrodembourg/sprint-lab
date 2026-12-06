# 0017 — Stabilise the keypoints when the tripod moves

- **Status:** Accepted (supersedes the drift measure and the gate of [0008](0008-camera-motion-gate.md))
- **Date:** 2026-12-06

## Context
ADR 0008 rejects every clip whose background drifts more than 0.03 body heights. The first protocol
session (two three-point starts, phone on a tripod, 4K 30 fps) was entirely rejected: the tripod
drifted and tilted (up to 285 px and 2.2°, mostly while the athlete got ready). A prototype that
registered each frame to a reference frame and mapped the keypoints back showed that the motion
is recoverable and that ignoring it is wrong: on IMG_6519 the uncorrected keypoints put the first
movement 0.26 s early (the tilt read as movement, double-leg push 0.56 s), the stabilised ones on
the frames where the athlete starts (checked visually), with trunk / shank angles moved by ~2°.
The frame-to-frame KLT accumulation of ADR 0008 also over-reads slow drifts (168 px accumulated
where the camera moved at most ~80 px on IMG_6520).

## Options
| Option | For | Against |
|---|---|---|
| Keep rejecting (ADR 0008) | simple, never wrong | rejects recoverable tripod wobble: no report at all |
| Raise the 0.03 h threshold | trivial | wrong reports (IMG_6519: early start, wrong angles) |
| **Register every frame to a reference frame, stabilise the keypoints if reliable** ✅ | recovers drift and tilt; one video pass also measures the drift without accumulation | parallax: a camera translating (hand-held) moves near and far points differently |
| Full video stabilisation (warp the images, re-run pose) | overlay stays aligned | pose re-run, black borders, no gain for 2D keypoints |

## Decision
`sprintlab.quality.stabilisation.register_background`: every frame where the athlete is detected
is registered **directly** to the first such frame (closest to the tripod set-up): ORB (2000
features, frames downscaled to 960 px), athlete box +25 % masked, cross-checked matches, RANSAC
similarity (shift, rotation, scale), ≥ 30 inliers. `camera_motion` derives from it the drift
(peak-to-peak displacement, in body heights), the rotation, the
scale change and the **precision** of each frame's mapping = inlier residual / √inliers (the
residual of one point, ~1 work pixel, is feature localisation noise and averages out).
The drift is measured at the corners and centre of the athlete's median box, so a tilt about the
athlete is not missed. The camera **moved** when the drift exceeds 0.03 h, the rotation exceeds
**0.5°** (angles against the horizontal would be off by the whole tilt, against ~0.5–1°
uncertainties), or a textured background (≥ 50 % registered) fails to register on more than 10 %
of the athlete's frames (a bump or a pan can hide in the unregistered frames).
- camera fixed → unchanged: no correction;
- camera moved and registration reliable (≥ 90 % of the athlete's frames registered, precision p95 ≤ 0.0033 h,
  a third of the 0.01 h set-position noise band, scale change ≤ 3 %) → keypoints stabilised
  before events and metrics, reason `camera_stabilised` (warning, verdict unaffected); the
  registration jitter enters the keypoint noise estimate, so uncertainties grow by themselves;
- otherwise → inconclusive `camera_moved`, with the reason the correction was refused.
`keypoints.parquet` stays in image pixels (web player); the annotated video maps the stabilised
skeleton back onto each frame. `camera_motion.check_camera` is shared by `analyze` and the
`events` / `metrics` commands, so they all see the same keypoints. The report shows a corrected
camera as a warning (HTML quality table, web quality panel). Elite library clips that needed a
correction are **posture-only** (ADR 0012): TV and training footage often pans or dollies, and the
parallax this leaves may bias times and distances.

## Consequences
- Real clips: IMG_6519 285 px / 2.2° → stabilised (precision 0.22 px = 0.00025 h), verdict ok;
  IMG_6520 147 px / 0.5° → stabilised (0.20 px). One registration pass costs ~25 s on a 4K clip.
- Synthetic tests: known drift + tilt recovered < 0.5 px / 0.05°, keypoints back on their true
  positions < 0.6 px, a block start on a drifting tripod gives the contacts within 20 ms, zoom and
  featureless backgrounds refused, a camera following the runner stays `camera_moved`.
- Stabilisation removes camera noise that used to mask athlete movements outside the start: the
  start detection must not take walking into position for the start (IMG_6520).
- Limits: parallax from a translating camera is not modelled (only rejected through the
  registration checks); angles relative to the horizontal use the reference frame's orientation.
