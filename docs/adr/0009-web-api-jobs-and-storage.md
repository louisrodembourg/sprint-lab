# 0009 — Web API: in-process analysis worker, SQLite, local storage

- **Status:** Accepted
- **Date:** 2026-11-29

## Context
Phase 2 puts the CLI pipeline behind a FastAPI app (ADR 0003). An analysis takes about a minute
per clip (RTMPose on a laptop CPU, all cores) and must not block HTTP requests; the browser needs
live progress. The app is local and single-user (no accounts); the public demo (Phase 4) will use
precomputed keypoints.

## Options
| Option | For | Against |
|---|---|---|
| **One worker thread in the API process, job state on the clip row (SQLite), progress by SSE** ✅ | no extra service, the pose model stays loaded, trivially testable | one process; analyses run one at a time |
| Celery / RQ + Redis | distributed, retries | a broker to run and test for one user; nothing to distribute (one CPU-bound job at a time) |
| `BackgroundTasks` of FastAPI | built in | no queue nor restart recovery; the model is reloaded per request |
| WebSocket for progress | bidirectional | progress is one-way; SSE reconnects by itself and works through the Vite proxy |

## Decision
- `sprintlab_api` (second module of the package, `api` extra: FastAPI, SQLModel, sse-starlette,
  uvicorn) is a thin layer over `sprintlab.analyze`; the core library never imports it.
- Tables `training_session` and `clip`; a clip goes `uploading → queued → running → done | failed`.
  `verdict` (ok / inconclusive) is the analysis result, `failed` + `error` a crash, so an
  inconclusive video is never shown as a server error.
- One daemon thread consumes a FIFO queue and calls `analyze(..., render=False, progress=...)`: the
  web player draws the skeleton itself, so no annotated video is encoded. Progress steps are written
  to SQLite (WAL mode) and streamed by `GET /api/clips/{id}/progress` (SSE, polled every 0.5 s,
  closed on a terminal status).
- Status changes that race (worker claiming a clip, a delete request) are single conditional SQL
  statements: a clip being uploaded or analysed cannot be deleted, a deleted clip is never analysed.
  Ids use SQLite `AUTOINCREMENT` (never reused) and timestamps are stored and returned as UTC.
- On start-up, clips left `running` are marked failed ("interrupted"), half uploads removed and
  `queued` clips re-queued.
- Before analysing, the worker writes `proxy.mp4`: H.264, upright, ≤ 1080 p, MP4 fast start, each
  frame at its original time relative to the first one, so the player's `currentTime` is the `t` of
  the reports and keypoints (iPhone HEVC `.mov` does not play in every browser).
- Files: `data/app/clips/<id>/source.<ext>` plus the analysis outputs, under the gitignored `data/`.
  Uploads are streamed to disk in 1 MB chunks (oversized bodies refused from `Content-Length`
  before parsing; a failed upload leaves nothing), limited to `.mp4/.mov/.m4v` and
  `SPRINTLAB_MAX_UPLOAD_MB` (default 1024). `sprintlab serve` binds 127.0.0.1 by default.

## Consequences
- Nothing to install besides Python; `docker compose` (Phase 2, PR G) runs a single container.
- Throughput is one clip at a time (≈ 1 min each): uploads of a whole session queue up, shown in the UI.
- Moving to a multi-user deployment would need a real job queue and authentication: out of scope.
- The web UI follows a session with one stream, `GET /api/sessions/{id}/progress` (`clip`,
  `removed`, then `end`): one stream per clip would exhaust the ~6 connections a browser opens per
  server once several clips are queued.
