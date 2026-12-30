# Roadmap

Each phase ends with a `phase-review` (what works, measured limits, next step) and a return to plan mode.

## Phase 0 — Tooling & skeleton ✅ done (2026-11-28)
- [x] Claude Code plugins (project scope) and language servers
- [x] uv project, src layout, ruff / mypy / pytest / coverage
- [x] pre-commit (large files, video block, ruff, gitleaks)
- [x] GitHub Actions CI (Python; web job active since Phase 2)
- [x] CLAUDE.md, ROADMAP.md, ADR 0001–0004, Apache-2.0
- [x] Project skills in `.claude/skills/`
- [x] Public GitHub repo + first green CI run
- [x] commit-msg guard rejecting AI attribution lines

## Phase 1 — MVP pipeline, end to end (CLI) ✅ closed (2026-11-29), real-data items carried over
Closed without a protocol-compliant session video: items marked ➡️ are carried over (norms → Phase 3, the others
need real videos → "Pending real data" below).
- [x] Capture guide (`docs/capture-protocol.md`, FR + EN) and video quality checker (`sprintlab qc`)
- ➡️ Ingestion + clip metadata schema (athlete profile done; clip metadata with calibration in PR 3)
- [x] Pose: RTMPose Halpe26 adapter (rtmlib, ONNX CPU; CoreML rejected), athlete tracking, Parquet keypoints, overlay render
- [x] CVAT pre-annotation export + annotation guide
- [x] Signal: swap fix, spike rejection, PCHIP gap filling, Butterworth with automatic cut-off (Challis; Winter rejected, ADR 0005), One-Euro baseline
- [x] Orientation: running direction (feet), camera side, front leg, sagittal frame (`sprintlab clean`)
- ➡️ Calibration cascade (cones / track marks / anthropometry) with confidence — PR 3b, needs a real session video
- [x] Events: set, first movement, rear/front foot off, touchdown / toe-off (sub-frame), clap start signal (`sprintlab events`), synthetic benchmark (`sprintlab bench-events`)
- [x] 25 metrics: set position angles, block timing, contact/flight times steps 1–4, first-stance trunk/shank/thigh-separation angles (`sprintlab metrics`, generated docs/metrics)
- ➡️ 2D CoM (de Leva 1996), touchdown distance, block-exit velocity — with calibration (PR 3b), once de Leva parameters are read in the source
- [x] Literature norms with verified citations: Bezodis 2019 (Tables 2–3), Walker 2021 (Tables 1–2) — same 8 World-class athletes, flagged as one cohort
- [x] Start type (`--start blocks|three-point`): three-point starts measured, set/push not compared with block-start norms
- ➡️ More norms (other cohorts, e.g. Ciacci 2017, Nagahara; three-point start references; Sports Med 2019 review is behind a login)
- [x] Comparison + advice ranking (`min(|z|,3) × importance × confidence`, ADR 0007), FR/EN coaching cues (evidence C), inconclusive gates
- [x] Fixed-camera check (ADR 0008): hand-held / panning clips are inconclusive with the real reason
- [x] Outputs: `sprintlab analyze` → report.json, annotated.mp4, static bilingual HTML report with angle curves
- ➡️ Within-athlete variability across the starts of a session (supported by `compare(within_sd=...)`, not yet computed)
- ➡️ Ground truth: ~150 hand-annotated frames + hand-labelled events
- ➡️ Benchmarks: RTMPose-m/-x vs MediaPipe vs YOLO26 (PCK, px error, fps, blur); event timing error (ms)

## Pending real data (from Phase 1, done as soon as a protocol session is filmed)
- [x] First real session analysed end to end in the web app (2026-12-06: two three-point starts, 30 fps, tripod drift stabilised, both conclusive) — not yet a protocol session (60 fps, clap, ≥ 3 starts)
- [ ] Analyse a protocol session (60 fps, clap, ≥ 3 starts); validate the camera-motion threshold on tripod clips
- [ ] Calibration cascade (PR 3b) + clip metadata, 2D CoM (de Leva 1996), touchdown distance, block-exit velocity
- [ ] ~150 hand-annotated frames + hand-labelled events; pose and real-video event benchmarks
- [x] Within-athlete variability over a session: SD (= SEM), minimal real change (Weir 2005), trend, typical start (`sprintlab session`, session page, ADR 0014) — to validate on the first protocol session
- [ ] Progression: best-start comparison, 5/10 m split proxy, PDF report (from Phase 3)

## Phase 2 — Web app MVP (FastAPI + React) ✅ closed (2026-11-30)
- [x] API: sessions, clip upload, analysis worker + SSE progress, reports (ADR 0009)
- [x] API: H.264 browser proxy with original frame times, range requests, filtered keypoint track, metric catalogue with elite references, committed OpenAPI schema
- [x] Web skeleton: Vite + React + TS strict, Tailwind light/dark, FR/EN, typed client generated from OpenAPI, Vitest + MSW, CI web job
- [x] Video player with skeleton overlay (frame-accurate: `requestVideoFrameCallback` media time → keypoint PTS), frame stepping, event timeline
- [x] Compare two own starts: side by side / overlay (opacity), B follows A frame by frame, piecewise sync on shared events; `ClipLike` ready for elite clips (Phase 3)
- [x] Angle curves synced with the video, measurement table with elite bands, advice cards with the priority calculation, quality block
- [x] Phase-normalised curves (event k at x = k) and measurement deltas B − A with the start closer to the elite
- [x] Sessions and history: create / delete sessions, drag-and-drop upload (start type remembered), live analysis progress (SSE), inconclusive reasons FR/EN
- [x] Playwright end-to-end tests (synthetic pose model, no weights); Dockerfile + docker compose (ADR 0011), both in CI
- [x] Skeleton video also for inconclusive clips (best effort, never loses the report)
- ➡️ Elite clip in the comparison (`ClipLike` ready) → Phase 3 elite library
- ➡️ Analysis time ~60–170 s per phone clip on a laptop CPU: show the queue position / estimate → Phase 3

## Phase 3 — Three-point references & elite library ✅ closed (2026-12-01), data-dependent items carried over
Scope set on 2026-11-30: three-point references first, then an elite library from training slow motions;
no personal progression before protocol videos; no queue/estimate PR (dropped).
- [x] Three-point proxy references: Shinohara & Maeda 2015 (no-block crouch start: single-leg push, contacts 1–2, `reliability: low`, flagged as from another start); sources examined in `norms/README.md`
- [x] Elite clip library: `sprintlab ingest-elite` (slow motion → real time with a verified capture rate, verdict full / posture_only / rejected), local only (ADR 0012)
- [x] Video-based elite profile (`sprintlab elite-profile`: median over athletes, robust SD, ≥ 5 athletes, aggregates only; used only where the literature has nothing, ADR 0013)
- [x] Elite clips in the comparison page (local library, slow motion lined up in real time, posture-only clips compare angles only; off in Docker)
- ➡️ Fill the library (≥ 5 athletes of training slow motions, side view, fixed camera) and publish the first profile → needs the user's clips
- ➡️ Three-point set-position angles (Dallaire 2023 and Slawinski et al. 2016 read on 2026-12-08 → "Next"; Lin 2025 needs the PDF); other cohorts (Ciacci 2017, Nagahara) → Phase 4 / when PDFs are available
- ➡️ TV clip ingestion with camera-motion compensation → Phase 4 (training slow motions chosen instead)
- ➡️ Intra-individual variability, MDC-based significance, progression tracking, best start, split proxy, PDF report → "Pending real data"
- ❌ Queue position / time estimate in the web app (dropped on 2026-11-30)

## Advice reliability (from the first real session) ✅ built (2026-12-15)
- [x] Borrowed references weigh less in the advice ranking (× 0.5, ADR 0019), and the UI says so on each card
- [x] Below 50 fps, contact / flight times are shown with low confidence but never raised as advice
- [x] Three-point set-position knee references from Dallaire 2023 (`reliability: low`, flexion → included angle documented)
- ❌ `block_time` reference from Slawinski et al. 2016 rejected: the start phase is timed from the signal in §2.2 and Fig. 1, from the first movement only in §2.3
- [x] Trunk at first take-off: Dallaire 2023 / Slawinski et al. 2016 cited as supporting evidence (no number published, weight unchanged)
- ➡️ Lin et al. 2025 (blocks vs three-point vs standing) — needs the PDF
- ➡️ Set window differs between the web app and a CLI re-run on the same keypoints (e.g. 100 vs 16 frames): investigate

## First 240 fps session (2026-12-25) — corrections
- [x] Three 240 fps clips filmed (two side views analysed, one rear view: not measurable by the tool)
- [x] Foot-off located by the toe speed; benchmark simulates the shoe rolling on its tip (ADR 0021)
- [x] Faster analysis: locate the start at a low frame rate, then full rate around it only (ADR 0022)
- [x] Waiting on one knee is no longer taken for the set position (ADR 0022)
- [ ] Faster still: person detector on 1 frame out of 8, clip read in parallel chunks (to benchmark)
- [ ] Two-hand start without blocks as its own start type

## Phase 4 — Extensions
- [ ] Acceleration / max-velocity analysis (second camera position)
- [ ] Pose fine-tuning on sprint frames (motion-blur augmentation); MLflow if justified
- [ ] Optional two-camera setup / 3D
- [ ] Hugging Face Spaces demo (Docker Space, precomputed keypoints, aggregated elite stats)
