# 0012 — Elite clip library: local storage, slow-motion timing, usage verdicts

- **Status:** Accepted
- **Date:** 2026-11-30

## Context
Phase 3 adds a video-based elite reference from training slow motions (side view, fixed camera).
Such clips are not ours to publish, their real frame rate is often unknown (YouTube re-encodes
240 fps footage to 30 fps), and the public demo may only show aggregated elite statistics.

## Options
| Concern | Chosen | Rejected (why) |
|---|---|---|
| Storage | **`data/elite/<athlete>/<clip>/` (gitignored)**: keypoints, report, meta | `artifacts/elite/` in git, as the first skill draft said (per-athlete trajectories would be public) |
| Slow motion | **`time_scale` = playback / capture fps**, applied to the keypoint times after pose; events, durations, curves in real time; camera check and overlay in video time | Re-timing the video file (lossy, slow); ignoring it (durations 8x too long) |
| Unknown capture rate | **`posture_only`**: angles are kept, durations never used | Guessing 240 fps (a wrong guess silently corrupts every time) |
| Verdict | **`full` / `posture_only` / `rejected`** from the report reasons | Manual only (not reproducible) |

## Decision
`sprintlab ingest-elite <video> --athlete … --sex … --start … [--capture-fps 240 --capture-check "…"]`
analyses the clip with `analyze(time_scale=…)` and writes `meta.json` (`ClipMetadata`). A capture
rate needs a stated check; a rate below the file's own rate is refused. `rejected` when the camera
moved, no start was found, the video failed QC or too few metrics were measurable.

## Consequences
- Slow-motion clips give sub-frame-accurate durations at the capture rate (synthetic 240→30 fps
  test: contacts within the detector's own accuracy).
- No audio start signal for slow motions; their overlay has no phase labels.
- The aggregated profile (Phase 3 PR C) reads only `meta.json` + `report.json`, and only aggregated
  numbers leave `data/`.
- The local app lists usable clips (`GET /api/elite`, `SPRINTLAB_ELITE_DIR`) and serves their report,
  keypoints (video clock) and an H.264 copy made at ingestion, for the comparison page only. In the
  comparison, event times are real times: A's video time × its scale → shared events → B's real
  time ÷ B's scale = B's video time.
- Serving per-athlete clips is a switch, `SPRINTLAB_ELITE_LIBRARY` (on for `sprintlab serve`, **off in
  the Docker image**): any public deployment shows aggregated elite statistics only. CLI and app
  share one library root (`SPRINTLAB_ELITE_DIR`). A posture-only clip has an unknown clock: outside
  the shared events, B follows their average speed instead of real time.
