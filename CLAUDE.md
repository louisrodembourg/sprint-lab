# CLAUDE.md — Sprint Lab

Computer-vision tool that analyses sprint starts (set position, block exit, steps 1–4) from a single
side-view phone video, compares them to an elite target profile (literature norms + elite videos) and
produces ranked, sourced, confidence-scored coaching cues. Also a recruiter-facing portfolio project.

## Working agreement
- **Plan mode before every phase.** No code for a new phase until its plan is validated.
- Questions to the user: batches of ≤ 4, multiple choice with a recommendation.
- End of every phase: run the `phase-review` skill (what works, measured limits, next step).
- One feature = one branch = one PR; CI green and review (`/code-review`, pr-review-toolkit) before merge.
- Verify current library/model versions (PyPI, npm, GitHub releases, context7) before adopting them.
- Conversation in French; **code, docs, ADRs in English; UI bilingual FR/EN.**

## Hard rules
- **Videos never enter git** (`data/` is gitignored, pre-commit blocks video extensions). Only extracted
  keypoints / metrics (`artifacts/`) are versioned.
- **No metric without a source and a test** → `add-biomech-metric` skill.
- **No norm value without a verified citation** (paper, table/page, population, n) → `add-literature-norm`.
  Never invent a number; mark unreliable norms `reliability: low`. Only exception: the computed
  elite video profile (ADR 0013, cohort `video_library`, `reliability: low`, used only where nothing
  is published), traceable to `artifacts/elite_profile.json` (commit, version, pose models).
- Every structural choice gets an ADR → `decision-record` skill.
- The tool gives indications, not a coach's verdict: every measurement carries a confidence, and
  low-quality videos get an explicit "inconclusive" result.
- Public demo shows only the user's own runs and **aggregated** elite statistics, never per-athlete elite
  trajectories.

## Stack & conventions
- Python 3.13, uv (`uv sync`, `uv run ...`), src layout: `src/sprintlab/` (core lib, no UI deps) and
  `src/sprintlab_api/` (FastAPI, `api` extra, installed by the dev group; run with `sprintlab serve`).
  API tests use `fastapi.testclient` (httpx2) and `FakePoseModel` via `create_app(model_factory=...)`.
  `docs/api/openapi.json` is generated (`sprintlab openapi`); a test fails if it is stale.
  The web player gets `proxy.mp4` (H.264, upright, ≤ 1080 p, same frame times as the source).
- `SPRINTLAB_POSE_MODEL=synthetic` replays the synthetic block start instead of detecting (E2E,
  demo); never on real footage. `SPRINTLAB_WEB_DIST` makes FastAPI serve the built app (SPA fallback).
- Web (`web/`): Vite + React 19 + TypeScript **5.9** (TS 7 not yet supported by typescript-eslint /
  openapi-typescript), Tailwind 4 (dark mode = `dark` class on `<html>`), React Router, React Query,
  i18next (FR reference locale `src/locales/fr.ts`; `en.ts` is type-checked against it, default FR).
  `src/api/schema.d.ts` is generated from `docs/api/openapi.json` (`npm run gen:api`, CI fails if stale);
  calls go through `api` / `unwrap` in `src/api/client.ts`. Tests: Vitest + Testing Library + MSW 3
  (`src/test/server.ts`, `renderApp`); jsdom has no EventSource, tests drive `FakeEventSource`.
  Uploads use XMLHttpRequest (upload progress), live clip state comes from **one SSE stream per session**
  (`/api/sessions/{id}/progress`, ends with `end`; browsers allow ~6 connections per server) into the
  React Query cache (`useSessionProgress` → `storeClip`); at most 2 uploads at a time.
  Types come from `Schemas` in `src/api/client.ts` (openapi-fetch's `Readable`: tuples become arrays).
  Player: the frame on screen = `frameAt(track.t, mediaTime)` (PTS lookup, `src/player/frames.ts`);
  seeking goes through `seekTime` to land inside a frame. Analysis tests use a real report
  (`src/test/fixtures/report.json`, synthetic block start) and the API's catalogue; analysis step names are translated under `steps.*`.
  Comparison (`src/compare/`): anchors = start events in order (`touchdown_1`…), `mapTime` is linear
  between shared anchors and slope 1 outside; B is never played, it is seeked to A's mapped time.
  Elite clips (`e:<clip_id>` in the URL) carry `time_scale`: map in real time, convert back to video
  time; posture-only clips compare angles only. `SPRINTLAB_ELITE_LIBRARY=0` (Docker default) removes
  the `/api/elite` routes: never serve per-athlete elite clips from a public deployment. Node ≥ 22.22; regenerate the lockfile with npm 11
  (`npx npm@11 install`: npm 10.9 crashes resolving vitest's optional peers), CI uses `npm ci`.
- Lint/format: ruff (line length 100). Types: mypy `--strict`. Tests: pytest (+ pytest-cov).
- Angles in degrees, times in seconds, distances in metres **and** normalised ratios (leg length / height).
- Image coordinates: pixels, origin top-left, y down; convert to a right-handed sagittal frame
  (x = running direction, y = up) before computing metrics.
- Keypoints storage: Parquet long format `frame, t, kp, x, y, conf`; clip metadata as pydantic → JSON;
  sessions in SQLite (SQLModel).
- Benchmarks: versioned JSON + generated Markdown tables in `docs/benchmarks/` (git hash + model versions).
- Derived personal data (keypoints, overlays) defaults to `data/derived/` (gitignored); model weights
  live in `~/.cache/sprintlab/models` (override with `SPRINTLAB_CACHE`).
- Frame timing: always decoded-frame PTS via `sprintlab.io.video` (never index / fps); images for pose
  are rotated upright (`iter_bgr_frames`). Frame index = decoded-frame index, shown on overlays.
- Tests needing model weights are skipped unless `SPRINTLAB_INTEGRATION=1`; CI uses `tests/fakes.py`.
- Metrics are registered with `@metric` in `sprintlab.metrics`; `docs/metrics` is generated
  (`sprintlab docs-metrics`) and a test fails if it is stale. Angle conventions = Bezodis 2019 /
  Walker 2021 (segments anticlockwise from forward horizontal, distal→proximal; joints 180° = straight).
- Norm YAML: top-level `_`-prefixed keys are anchors only; `population.cohort` identifies athletes so
  overlapping samples are never averaged as independent; `start_type` (blocks / three_point) is
  required — the user currently trains with three-point starts (`--start three-point`). Norm
  `start_type` may also be `crouch_no_blocks` (no-block proxy). For a three-point clip
  `applicable_norms` takes: same start > crouch_no_blocks (any phase) > blocks (steps only), proxies
  flagged as transferred; never pooled. UI and reports say "reference", not "elite". Times measured
  from a force onset are never entered (our onset is the first visible movement).
- Session variability (`sprintlab.session`, `sprintlab session <folder>`, `/api/sessions/{id}/summary`): the own SD can be passed to `compare_all(within_sd=...)`. Source PDFs live in `data/papers/` (gitignored).
- Coaching cues: `cues/*.yaml`, FR/EN per metric and direction (above/below), evidence level C;
  a test fails if a metric with a norm has no cue. `sprintlab analyze` writes `data/derived/<clip>/`
  (report.json, report.html, annotated.mp4) and exits 2 when inconclusive.
- PyAV and OpenCV both bundle libavdevice on macOS (harmless duplicate-class warning): never use
  OpenCV for video I/O, only for drawing / image ops.
- Commits: Conventional Commits (`feat:`, `fix:`, `docs:`, `chore:`, `test:`, `refactor:`), squash-merged PRs.
- **No AI attribution anywhere in git/GitHub** (no `Co-Authored-By`, no "Generated with", no session links) — enforced by
  the `attribution` setting and the `no-ai-attribution` commit-msg hook; never bypass with `--no-verify`.
- GitHub Actions: pin exact release tags when the action has no floating major tag (e.g. `astral-sh/setup-uv@v10.4.0`).
- Merge only after CI is green **and** the user approves.

## Commands
```bash
uv sync                      # install
uv run pytest --cov          # tests + coverage
uv run ruff check . && uv run ruff format --check . && uv run mypy
uv run pre-commit run --all-files
uv run sprintlab serve       # API on :8000
cd web && npm ci && npm run dev   # UI on :5173, /api proxied to :8000 (SPRINTLAB_API to change)
cd web && npm run typecheck && npm run lint && npm test
cd web && npm run e2e              # Playwright (builds, fresh data in web/e2e/.data)
docker compose up --build          # the whole app on :8000
```

## Decisions (ADRs in docs/adr/)
- [0001](docs/adr/0001-pose-model.md) RTMPose (Halpe26, feet keypoints) via rtmlib; MediaPipe & YOLO26 as benchmark baselines only.
- [0002](docs/adr/0002-2d-sagittal-analysis.md) 2D sagittal analysis from one fixed side-view camera; no monocular 3D in MVP.
- [0003](docs/adr/0003-app-stack.md) FastAPI + React (Vite, TypeScript) from the start; Python core decoupled from UI.
- [0004](docs/adr/0004-storage-and-tooling.md) Parquet/JSON/SQLite storage; uv; versioned benchmark files; Apache-2.0.
- [0005](docs/adr/0005-trajectory-cleaning.md) Swap fix with margin, Hampel spikes, PCHIP gaps, zero-lag Butterworth, cut-off by residual autocorrelation (Challis 1999) — Winter residual analysis rejected on a synthetic benchmark.
- [0006](docs/adr/0006-event-detection.md) Onsets by broken-stick fit on signed, unfiltered displacement; contacts from toe speed + fitted ground line; uncertainties from the synthetic benchmark.
- [0007](docs/adr/0007-comparison-and-advice.md) Same-cohort norms never pooled; advice only for significant unfavourable deviations, ranked `min(|z|,3) × importance × confidence` (× transfer, ADR 0019); inconclusive gates.
- [0008](docs/adr/0008-camera-motion-gate.md) Fixed-camera check: background KLT flow (athlete masked), drift > 0.03 body height → inconclusive `camera_moved` (drift measure and gate superseded by 0017).
- [0019](docs/adr/0019-transferred-references-and-low-fps.md) Advice priority × 0.5 when the reference is from another start type (`transfer_weight`, confidence unchanged); contact / flight times below 50 fps get confidence 0.25 (shown, never advised).
- [0020](docs/adr/0020-spike-test-and-step-numbering.md) Spike = jump away *and back* within 55 ms (threshold 0.15 h, h = 95th percentile box); step 1 must be the foot that left its block first, else nothing is numbered; event benchmark: tune on seeds 1000+, publish seeds 5000+.
- [0021](docs/adr/0021-foot-off-by-toe-speed.md) Rear / front foot-off = last upward crossing of 1 h/s by the toe before it is 0.15 h away (not the displacement onset: the shoe rolls on its tip, 0.02–0.05 h drift, before leaving); benchmark simulates that drift.
- [0022](docs/adr/0022-two-pass-pose.md) Clips ≥ 100 real fps: first pass at ~30 fps finds the start, only the start is read frame by frame (`meta["measured_frames"]`); joined detections elsewhere are for display: every measurement uses `PoseSequence.measured()`. `sprintlab pose --every-frame` reads everything.
- [0018](docs/adr/0018-start-anchored-on-the-sprint.md) Start anchored on the sprint (fastest sustained hip run > 1 h/s, cleaned hips, runs ≥ 0.15 s): set = last still run before it; search starts after the hips were last > 0.10 h away from it (walking in, kneeling; ADR 0022); fallbacks warn.
- [0017](docs/adr/0017-camera-stabilisation.md) Frames registered to a reference frame (ORB + RANSAC similarity, athlete masked); moved = drift (athlete box corners) > 0.03 h, tilt > 0.5° or > 10 % frames unregistered; reliable registration (≥ 90 % frames, precision ≤ 0.0033 h, scale ≤ 3 %) → keypoints stabilised (`camera_stabilised`, shared `check_camera`), else `camera_moved`; `keypoints.parquet` stays in image pixels; stabilised elite clips are posture-only.
- [0009](docs/adr/0009-web-api-jobs-and-storage.md) Web API `sprintlab_api` (`api` extra): one in-process worker thread, clip status in SQLite, SSE progress, files in `data/app/`.
- [0016](docs/adr/0016-athlete-selection-moving-speed.md) Athlete track = presence × height × median limb speed over continuous movements (≥ 0.3 s, > 0.5 h/s, keypoints 0.1 s apart) — robust to long set holds and spikes.
- [0014](docs/adr/0014-session-variability.md) Session variability: SEM = SD of the athlete's starts, MD = SEM × 1.96 × √2 (Weir 2005), trend flagged at α 0.10, ≥ 3 conclusive starts; typical start until a performance outcome exists.
- [0013](docs/adr/0013-video-elite-profile.md) Video elite profile: median over athletes, 1.4826 x MAD, ≥ 5 athletes, aggregates only; literature first, video only where nothing is published (`elite_profile.references`).
- [0012](docs/adr/0012-elite-clip-library.md) Elite clips in `data/elite/` (never committed); slow motion via `analyze(time_scale=playback/capture)`; usage full / posture_only / rejected.
- [0011](docs/adr/0011-packaging-and-e2e.md) One Docker image (web build + FastAPI serving `web/dist`), local-only compose; E2E with Playwright on the built app and `SPRINTLAB_POSE_MODEL=synthetic`.
- [0010](docs/adr/0010-web-frontend-stack.md) Web: Tailwind 4 + own components, TanStack Query, React Router, i18next (FR reference), openapi-typescript/openapi-fetch, Vitest + MSW, TypeScript 5.9.

## Capture constraints (user's setup)
Phone HD, **60 fps max** (16.7 ms/frame → contact times ±1 frame, confidence "medium"), single fixed tripod,
side view, camera side and front leg auto-detected. Calibration cascade: cones at known distances >
track markings > anthropometric scale. Max-velocity analysis needs a second camera position (Phase 4).
