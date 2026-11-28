# 0004 — Storage formats, dependency management, experiment tracking, licence

- **Status:** Accepted
- **Date:** 2026-11-28

## Context
We store per-frame keypoints, clip metadata, computed metrics, user sessions and benchmark results. Raw
videos (personal and elite) must never be published. The repo must be reproducible and public.

## Decision
- **Keypoints:** Parquet, long format (`frame, t, kp, x, y, conf`) — compact, typed, pandas/polars-friendly.
- **Clip metadata & metrics:** pydantic models serialised to JSON (schema-validated, diff-friendly).
- **Sessions/history:** SQLite via SQLModel (single file, no server).
- **Raw videos:** `data/` (gitignored + pre-commit guard). Only derived artifacts are versioned.
- **Dependencies:** uv with a committed `uv.lock` (fast, reproducible). Alternative considered: Poetry (slower, no Python version management).
- **Experiment tracking:** versioned JSON results + generated Markdown tables in `docs/benchmarks/`, each run tagged with git hash and model/weights versions. MLflow only if Phase 4 fine-tuning justifies it.
- **Licence:** Apache-2.0 (compatible with rtmlib/RTMPose and MediaPipe; patent clause). YOLO26 (AGPL) is an optional benchmark-only extra.

## Consequences
- A schema module (`sprintlab.io.schemas`) is the single source of truth for formats.
- Benchmark tables are readable directly on GitHub; no external service needed.
