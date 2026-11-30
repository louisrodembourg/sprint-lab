---
name: ingest-reference-clip
description: Add an elite (or teammate) reference sprint video to Sprint Lab's library — quality control (view angle, real fps, camera stability, limb visibility, blur), athlete/race/source metadata, usability verdict, and keypoint extraction — while keeping the video itself out of git. Use this whenever the user shares, downloads or mentions a reference clip (YouTube training video, TV race footage, slow motion, coach analysis) to compare against.
---

# Ingest a reference clip

Elite videos are heterogeneous: panning cameras, non-lateral angles, zooms, broadcast slow motion with
unknown frame rate. Using a bad clip silently corrupts the elite profile, so each clip gets a recorded
quality check and an explicit verdict on what it may be used for.

## Steps
1. **Store locally:** the user downloads the video (respecting the site's terms) to `data/raw/elite/` (gitignored). Never commit it, never upload it anywhere, never download it yourself.
   Then run `uv run sprintlab ingest-elite <video> --athlete "…" --sex M --start blocks [--capture-fps 240 --capture-check "…"]` (ADR 0012): it analyses the clip into `data/elite/<athlete>/<clip>/` (report, keypoints, `meta.json`) and gives the verdict below.
2. **Metadata** (`data/elite/<athlete>/<clip>/meta.json`, pydantic `ClipMetadata` in `sprintlab.elite`): athlete, sex, PB at the time, race/session, date, source URL, licence/usage note ("personal analysis only"), declared fps, **verified fps** (how it was verified, or `unknown`), slow-motion factor if any, camera side, front leg.
3. **Quality control** (`uv run sprintlab qc <video>`), recorded in the metadata:
   - view angle: estimated deviation from a true profile (from shoulder/hip widths and lane-line orientation)
   - camera motion: static / pan / zoom (background optical flow)
   - visibility: fraction of frames with hips, knees, ankles, heels, toes above confidence threshold, for each side
   - blur score and resolution of the athlete's bounding box
   - phases covered (set, block exit, steps 1–4…)
4. **Verdict** (field `usage`):
   - `full` — static camera, near-profile, verified fps → posture **and** temporal metrics
   - `posture_only` — usable angles but fps unknown or camera moving → no times, no velocities
   - `rejected` — with reason
5. **Keypoints** are saved by `ingest-elite` next to the report (`data/elite/…/keypoints.parquet`), with the model version. Run event detection and visually check events on 3–4 frames; record manual corrections if any.
6. Tell the user the verdict and what the clip will contribute to the elite profile.

## Done when
- Metadata + QC + verdict + keypoints exist under `data/elite/`, `git status` shows no video or keypoint file, and the clip appears in `sprintlab elite-list`.
- Public outputs (demo) only ever use aggregated statistics from these clips, never per-athlete trajectories.
