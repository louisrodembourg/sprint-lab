# 0007 — Comparison with elite norms and advice ranking

- **Status:** Accepted; ranking formula amended by [0019](0019-transferred-references-and-low-fps.md)
- **Date:** 2026-11-29

## Context
`sprintlab analyze` must turn 25 metrics into a short, ranked list of corrections that a sprinter
can act on, without overstating what a single 60 fps phone video and 8-athlete reference samples
can support. The literature gives a mean ± SD per metric and, for two variables only, a direction
associated with first-stance performance (Walker 2021). It does not say which cue fixes a deviation.

## Decision
1. **Reference per metric.** Norms of the same `population.cohort` (the same athletes in two
   papers) are never pooled; the most reliable one is kept. Norms of different cohorts are pooled
   with an n-weighted mean and the pooled SD of the union of the samples (within- plus between-study
   spread). If the sources disagree on the direction, no direction is asserted (`target`).
2. **Significance.** A deviation counts only if `|value − mean| > max(elite SD, measurement
   uncertainty ⊕ own trial-to-trial SD)` **and** it is on the unfavourable side (any side for a
   `target` norm). Being better than the elite mean on a "higher/lower is better" variable is never
   turned into advice.
3. **Ranking.** `priority = min(|z|, 3) × importance × confidence`, with
   `confidence = measurement confidence × reliability weight` (high 1.0, medium 0.85, low 0.5).
   The cap at 3 SD stops one extreme value (often a measurement problem) from dominating. Advice
   below a confidence of 0.3 is dropped. The report shows the full calculation for every item.
4. **Cues and drills** live in `cues/*.yaml` (FR/EN, one per metric and direction), explicitly
   labelled **evidence level C** (coaching heuristics written for Sprint Lab, not study findings).
5. **Inconclusive instead of advice** when the video is unreadable or fails QC, no block start is
   found, the detected events are implausible (set position < 0.2 s, rear foot leaving after the
   front foot), fewer than half of the metrics are measurable, or their median confidence is < 0.4.
   In the last case the metric values are kept but no elite comparison is shown. Stale keypoints
   (a re-filmed or trimmed clip) are recomputed, never silently used.

6. **Start type.** Every norm records the start its athletes performed (`start_type`). A clip
   analysed as a three-point start is never compared with block-start set-position or push
   references (posture without pedals and with one hand down is different); block-start first-step
   references are kept with an explicit "block-start reference" flag.

## Alternatives considered
- **Raw z ranking** (no importance): would put descriptive variables of n = 8 studies (e.g. rear
  shank angle, SD 2°) on top of the two variables with a performance link.
- **Learned weights**: no labelled dataset of sprinters with performance outcomes to fit them.
- **Averaging Bezodis 2019 and Walker 2021** as two samples: they report the same 8 athletes; this
  would halve the apparent uncertainty for no new information.

## Consequences
- With only one elite cohort so far, many set-position variables will be flagged: their SDs are
  small (n = 8) and they are weighted low (0.3) accordingly. More cohorts will widen the references.
- The reliability weights, the 0.3 / 0.4 confidence gates and the 3 SD cap are judgement calls, kept
  as named constants (`sprintlab.advice`, `sprintlab.analyze`) to be revisited once real sessions
  and within-athlete variability (Phase 3) are available.
- The "half of the metrics" gate counts all 25 metrics: a clip that stops after the block exit
  (10/25) is inconclusive even if those 10 are reliable. Conservative on purpose; to revisit with
  per-phase gates when real clips show how often this happens.
- Set-position angles are correlated (hip height drives several): the list can repeat one root
  cause. Grouping related advice is left for the UI phase.
