# 0011 — Packaging (Docker) and end-to-end tests

- **Status:** Accepted
- **Date:** 2026-11-29

## Context
Phase 2 ends with an app someone else can run in one command, and with a test that drives the
real stack: browser → React → FastAPI → worker → analysis → video and keypoints back to the
player. Real pose estimation needs ~100 MB of weights and a minute per clip, and the repo holds no
videos.

## Options
| Concern | Chosen | Rejected (why) |
|---|---|---|
| Serving the UI | **FastAPI serves `web/dist`** (SPA fallback, `SPRINTLAB_WEB_DIST`) | nginx in front (second process, more config for a single-user local app) |
| Image | **one multi-stage image** (Node build → Python slim + uv) | two images web/API (needs a proxy, CORS) |
| E2E pose | **synthetic pose model** replaying `synthetic_start` (`SPRINTLAB_POSE_MODEL=synthetic`) | real RTMPose in CI (weights download, minutes, no ground truth); mocked API (would not test the stack) |
| E2E runner | **Playwright** (Chromium) on the built app | Cypress (heavier, no multi-tab need) |

## Decision
`docker compose up` builds one image serving the app on `127.0.0.1:8000` only, with `data` and
`models` volumes. The E2E test builds the app, starts `sprintlab serve` with the synthetic model on
a fresh data folder, uploads a generated 60 fps video, and checks the analysis page (skeleton
pixels drawn, seek on events), English, and the comparison. CI runs it, and builds and starts the
Docker image and analyses a clip in it.

## Consequences
- The whole pipeline is exercised on every PR without weights; the synthetic model's report is the
  same known start as the event benchmark.
- The synthetic model must never be used on real footage: its provenance says so in every report.
- The README animation comes from the same E2E run (`CAPTURE=1`, `tests/ui_gif.py`).
