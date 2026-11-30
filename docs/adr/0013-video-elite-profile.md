# 0013 — Elite profile from videos: aggregation and priority over the literature

- **Status:** Accepted
- **Date:** 2026-11-30

## Context
The local library (ADR 0012) yields per-clip measurements of elite athletes from training slow
motions. They can fill gaps the literature leaves (three-point set-position angles), but they come
from 2D video through our own pipeline, from a sample we choose, and individual athletes' values
must not be published.

## Options
| Concern | Chosen | Rejected (why) |
|---|---|---|
| Aggregation | **median over athletes** (each athlete = median of their clips, identified by slug), **robust SD = 1.4826 x MAD, floored at the median measurement uncertainty** (frame-quantised times often tie); values below the advice confidence threshold left out | mean ± SD over clips (one athlete filmed 10 times would dominate; outliers) |
| Publication | **only metrics with ≥ 5 athletes**, aggregates only, in `artifacts/elite_profile.json` + table | per-clip values in git (identifiable trajectories) |
| Durations | only from `full` clips (verified capture rate) | posture-only clips (times not real) |
| Priority | **literature first** (incl. flagged proxies); the video profile only where nothing published exists, own cohort `video_library`, `reliability: low`, importance 0.2, evidence C | pooling with the literature (different methods and samples, ADR 0007) |

## Decision
`sprintlab elite-profile` aggregates the library; `references(start_type)` returns the literature
norms (`applicable_norms`) and adds a video norm for a metric only when none exists for that start
type. Reports add a `video_reference` caveat and the app labels such rows "référence vidéo".

## Consequences
- Nothing changes until 5 usable athletes exist for a metric: no profile file is written.
- A video reference can produce advice, but with the lowest weight and a visible label.
- The profile records the git commit, the sprintlab version and the pose models used.
- With an odd number of athletes the median is one athlete's own value: acceptable because no
  names or per-athlete values are published, but it is not an anonymisation guarantee.
- This is the only norm without a literature citation (CLAUDE.md exception): it is traceable to
  the artifact instead, and always `reliability: low`.
- The Docker image ships `artifacts/`, so the app and the CLI use the same references.
