# Sprint Lab

[![CI](https://github.com/louisrodembourg/sprint-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/louisrodembourg/sprint-lab/actions/workflows/ci.yml)
![Python 3.13](https://img.shields.io/badge/python-3.13-blue)
![coverage 94%](https://img.shields.io/badge/coverage-94%25-brightgreen)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-green)](LICENSE)

**Biomechanical analysis of sprint starts from a single phone video — compared with elite athletes
from the sprint-science literature, with ranked, sourced and confidence-scored coaching cues.**

<img src="docs/assets/demo.gif" alt="Skeleton and detected events on the author's own three-point start" width="480">

<sub>The author's own three-point start, filmed from the side on a tripod at night (half speed, 30 fps).
The overlay shows the frame index, its time and the detected phase (push, flight, step 1–4). The
tripod drifted during the clip: frames are registered to a reference frame and the keypoints are
stabilised before any metric is computed.</sub>

> Phase 1 (CLI pipeline), Phase 2 (web app) and Phase 3 (three-point references, elite clip library)
> are built, and the first real session (two three-point starts) has been analysed end to end; the
> hand-labelled benchmarks and the first elite video profile are pending. See [ROADMAP.md](ROADMAP.md).

## What it does
- **Quality gate first:** real frame rate and timing from decoded PTS, blur, resolution, and a
  camera check: frames are registered to a reference frame (ORB + RANSAC, athlete masked); a tripod
  that drifts is compensated and the keypoints stabilised, a hand-held or panning clip is reported as
  *inconclusive* with the reason instead of producing wrong numbers
  ([ADR 0017](docs/adr/0017-camera-stabilisation.md)).
- **2D pose** with RTMPose (Halpe26, including heels and toes), athlete tracking, left/right swap fix,
  spike removal, gap filling and zero-lag Butterworth filtering with an automatic cut-off.
- **Events:** the start is anchored on the sprint itself (walking in and kneeling are skipped,
  [ADR 0018](docs/adr/0018-start-anchored-on-the-sprint.md)), then set position, first movement, rear/front foot off, touchdown and toe-off of steps 1–4
  (sub-frame), optional clap start signal from the audio track.
- **25 metrics** (set-position angles, push time, contact/flight times, first-stance angles), each
  with a definition, an uncertainty and a synthetic test — [docs/metrics](docs/metrics/).
- **Comparison with reference norms** from verified citations (Bezodis 2019, Walker 2021; Shinohara
  & Maeda 2015 for starts without blocks): a deviation is significant only if it exceeds both one
  reference SD and the measurement uncertainty; advice is ranked by
  `min(|z|, 3) × importance × confidence` and shows the full calculation. A three-point start uses
  the closest published start type, flagged as borrowed, never pooled with another cohort and
  weighted × 0.5 in the ranking ([ADR 0019](docs/adr/0019-transferred-references-and-low-fps.md)).
- **Elite clip library (local only):** `sprintlab ingest-elite` analyses training slow motions in
  real time (verified capture rate, e.g. 240 fps played at 30 fps → ×0.125) and records what each
  clip may be used for (full / posture only / rejected, with reasons). `sprintlab elite-profile`
  publishes only aggregates (median over ≥ 5 athletes, robust SD) and the profile is used only where
  the literature has nothing ([ADR 0012](docs/adr/0012-elite-clip-library.md),
  [ADR 0013](docs/adr/0013-video-elite-profile.md)). Clips and per-athlete data never leave the machine.
- **Outputs:** `report.json`, a bilingual (FR/EN) static HTML report with angle curves, and an
  annotated video. Block and three-point starts are supported.
- **Web app (FR/EN, light/dark):** training sessions, drag-and-drop upload with live analysis
  progress, a frame-accurate skeleton player (`requestVideoFrameCallback` media time → keypoint
  PTS), event timeline, synced angle curves, measurements against elite bands, advice cards with
  their calculation, and the comparison of two starts synced piecewise on their shared events —
  including a local elite slow motion lined up in real time (disabled in the Docker image).

## Architecture
```mermaid
flowchart LR
  V[phone video] --> QC[quality: QC + fixed camera]
  QC --> P[pose: RTMPose Halpe26]
  P --> S[signal: swaps, spikes, gaps, Butterworth]
  S --> G[geometry: direction, front leg, sagittal frame]
  G --> E[events: set, push, contacts 1-4]
  E --> M[metrics registry]
  M --> C[compare: literature norms + video profile]
  L[elite slow motions, local] --> C
  C --> A[advice: ranked cues FR/EN]
  A --> R[report: JSON, HTML, annotated video]
  R --> API[FastAPI: sessions, worker, SSE, H.264 proxy]
  API --> WEB[React: player, curves, compare]
```
The core library (`src/sprintlab/`) has no UI dependency; the FastAPI API (`src/sprintlab_api/`)
runs analyses in a background worker and the React app (`web/`) uses a client generated from its
OpenAPI schema. Every structural choice is an [ADR](docs/adr/).

## Results so far
Event detection on 20 synthetic starts with known times ([full tables](docs/benchmarks/events-synthetic.md)) — an algorithmic lower bound, not yet real-video error:

| event (60 fps) | bias (ms) | sd (ms) | max abs error (ms) |
|---|---|---|---|
| first movement | +7.0 | 13.0 | 41.7 |
| front foot off | −2.7 | 5.3 | 13.3 |
| touchdown | +0.9 | 2.0 | 5.7 |
| toe-off | +5.5 | 6.4 | 15.1 |

## First real session
Two of the author's three-point starts, filmed on a tripod at 30 fps (the phone was not set to
60 fps) and analysed in the web app; both conclusive, both stabilised (tripod drift of 0.17 and
0.34 body heights, 100 % of frames registered, precision ≈ 0.2 px).

| measurement | start 1 | start 2 | reference used |
|---|---|---|---|
| front / rear knee in the set position | 102° / 121° | 102° / 106° | none at the time (now Dallaire 2023, three-point) |
| single-leg push | 0.26 s | 0.25 s | 0.22 ± 0.02 s, no-block crouch start (Shinohara 2015) |
| thigh separation at first toe-off | 78° | 79° | 102 ± 7°, **blocks** (Walker 2021) |
| trunk at first toe-off | 49° | 53° | 43 ± 3°, **blocks** (Walker 2021) |

What it taught us about the tool:
- The ranked advice was consistent across the two starts (knee drive at take-off, trunk lean through
  the first push), but every advice item came from a **block-start** reference. Part of the gap is
  the start type itself; borrowed references are flagged but still ranked like native ones.
- At 30 fps a 0.10 s contact is three frames: flight and contact times were flagged off target with
  z up to 6.5, which the frame rate alone can explain.
- Session variability needs at least three conclusive starts; two were filmed.

What changed ([ADR 0019](docs/adr/0019-transferred-references-and-low-fps.md)): borrowed references
now weigh half in the ranking; contact and flight times below 50 fps are shown with a 0.25
confidence and never advised; the set-position knees and the push (first movement → front-foot
take-off) have their first three-point references (Dallaire 2023, Slawinski et al. 2016, both
`reliability: low`). Re-analysed, both starts keep the same top advice (trunk lean and knee drive at
the first take-off, now flagged "reference from another start"), lose every contact/flight item,
and sit within one SD of the three-point set-knee reference.

## Limitations
- One fixed side-view camera, 2D sagittal plane only; the far-side limbs are partly hidden.
- At 60 fps one frame is 16.7 ms: contact times (~170–200 ms) carry about ±5–8 %. At 30 fps errors
  double to triple and some contacts are missed — below 50 fps contact and flight times are shown
  but never advised.
- The first movement is the least precise event (±20 ms on synthetic data).
- Distances, centre of mass and velocities need the calibration step (not built yet): today's
  metrics are angles and times.
- Block-start references come from one cohort of 8 world-class athletes. For a three-point start,
  18 of 25 metrics have a reference: 3 native but weak (set knees: Dallaire 2023, 15 university
  football players, flexion angles converted; push: Slawinski et al. 2016, 18 PE students, feet
  parallel) and 15 borrowed from another start (no-block crouch start, n = 9 university sprinters;
  or blocks), see [norms/README.md](norms/README.md). Trunk, hip and shank set angles have none.
- The elite video library is empty until training slow motions of ≥ 5 athletes are ingested, so no
  video profile is published yet.
- Pose accuracy and event timing on real videos are not benchmarked yet (hand annotations pending).
- Tripod drift is compensated; hand-held or panning clips are still rejected, and stabilised elite
  clips are used for posture only.

## Quickstart
With Docker (the web app at http://localhost:8000; videos stay in a local volume):
```bash
git clone https://github.com/louisrodembourg/sprint-lab.git && cd sprint-lab
docker compose up --build
```
Or the command line:
```bash
git clone https://github.com/louisrodembourg/sprint-lab.git && cd sprint-lab
uv sync
uv run sprintlab bench-events --fps 60          # synthetic event benchmark, no video needed
uv run sprintlab qc my_start.mov                # check a clip against the capture protocol
uv run sprintlab analyze my_start.mov --start three-point   # full analysis → data/derived/my_start/
```
Film following the [capture protocol](docs/capture-protocol.md) ([FR](docs/capture-protocol.fr.md)).
Pose model weights are downloaded on first use to `~/.cache/sprintlab/models`.

## Development
```bash
uv run pre-commit install
uv run pytest --cov
uv run ruff check . && uv run ruff format --check . && uv run mypy

# Web app: API + UI with hot reload
uv run sprintlab serve                 # http://127.0.0.1:8000/api
cd web && npm ci && npm run dev        # http://localhost:5173 (FR/EN, light/dark)
npm run typecheck && npm run lint && npm test
npm run e2e                            # Playwright, built app + synthetic pose model
```

## License
[Apache-2.0](LICENSE)
