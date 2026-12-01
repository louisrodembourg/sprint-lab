# 0014 — Within-athlete variability over a session and the minimal real change

- **Status:** Accepted
- **Date:** 2026-12-02

## Context
A deviation from a reference, or a change between two sessions, means something only if it is
larger than what the athlete's own starts already vary by (technique, reaction, measurement noise).
One athlete films 3–8 starts per session; there is no group, so no ICC can be computed.

## Options
| Concern | Chosen | Rejected (why) |
|---|---|---|
| Noise of one athlete | **SEM = SD of the athlete's conclusive starts** — the direct calculation of the SEM (Weir 2005, J Strength Cond Res 19(1):231–240, p. 237) | SEM = SD·√(1 − ICC) or √MSE (need several subjects) |
| Real change | **MD = SEM × 1.96 × √2** (Weir 2005, eq. 13, p. 238) | SEP-based interval (Weir eq. 15: needs an ICC) |
| Systematic error | **linear trend over the start order, flagged at α = 0.10** (Weir: a trials effect is systematic error, test it with a liberal α, pp. 236 and 239) | ignore it (fatigue would inflate the SD and hide itself as noise) |
| Minimum data | **≥ 3 conclusive starts with confidence ≥ 0.3** per metric, start types never mixed | 2 starts (no SD worth the name) |
| "Best" start | **most typical start** (smallest mean \|value − mean\| / SD) until a performance outcome exists | shortest push or contact (shorter is not better without the velocity it produced) |

## Decision
`sprintlab.session.summarise` computes per start type and metric: n, mean, SD (= SEM), CV, MD and
trend. `sprintlab session <folder>` analyses a folder (cached per session in
`data/derived/sessions/<folder>/<start>/`), prints the table, writes
`data/derived/session-<folder>.json` and lists, per start, which deviations stay significant once
the own SD is passed to `compare_all(within_sd=...)`. The API serves it at
`/api/sessions/{id}/summary`; the session page shows it with a link to compare the typical start.

Comparing a start with a reference, the threshold uses `max(measurement uncertainty, own SD)`,
not their quadrature sum: the SD of the athlete's starts already contains the measurement noise.

## Consequences
- With 3–8 starts the SD is a rough estimate: the n is shown next to every metric.
- A flagged trend means the SD mixes noise and fatigue/learning: shorten the session or rest more.
- The "best start" waits for calibration (block-exit velocity, 5 m time — PR B of this phase).
