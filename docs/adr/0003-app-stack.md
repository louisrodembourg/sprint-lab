# 0003 — Application stack: FastAPI + React

- **Status:** Accepted
- **Date:** 2026-11-28

## Context
The UI needs frame-accurate video playback with a skeleton overlay, synchronised side-by-side / overlay
comparison with an elite clip, time-series plots, tables and session history. It is also a portfolio piece.

## Options
| Option | Pros | Cons |
|---|---|---|
| Streamlit / Gradio | MVP in days, native HF Spaces | Poor control over frame-accurate synced video; generic look |
| **FastAPI + React (Vite, TypeScript)** | Full control (canvas overlay, `requestVideoFrameCallback`), professional result, typed API | ≈2× longer to first usable UI |

## Decision
FastAPI + React from the start (user choice). The analysis core (`sprintlab`) has no UI dependency and is
usable from the CLI; the API is a thin layer over it.

## Consequences
- Phase 1 delivers a CLI + static HTML report; the web app is Phase 2.
- API schemas are generated from pydantic models (OpenAPI → TypeScript types) to keep both sides in sync.
- HF Spaces demo will use a Docker Space.
