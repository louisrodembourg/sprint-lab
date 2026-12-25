# 0005 — Trajectory cleaning: swaps, spikes, gaps, filter and cut-off selection

- **Status:** Accepted (spike test amended by [0020](0020-spike-test-and-step-numbering.md))
- **Date:** 2026-11-28

## Context
Raw RTMPose keypoints are noisy, sometimes swap left/right labels in side view, and hallucinate
occluded joints (on real footage the far-side foot jumped onto a person in the foreground for 1–2
frames). Metrics need smooth, correctly labelled trajectories; contact detection needs signals that
are *not* over-smoothed. Phone videos have variable frame rates.

## Options considered
| Step | Options | Notes |
|---|---|---|
| Swaps | frame-to-frame nearest assignment / **assignment with a clear-margin rule** | Without a margin, the fixer flipped 84 frames of a clean real clip at leg crossings (ambiguous) and the error propagated; with the margin it flips 0 there and still fixes clear swaps (synthetic test). |
| Outliers | confidence threshold only / **+ 2D Hampel spike test (±3 frames, 0.15 body height)** | Confidence of the hallucinated foot was ~0.5: a threshold alone does not catch it. Spike test: left-ankle jumps > 15 % body height 12 → 0 on the real clip. |
| Gaps | linear / cubic spline / **PCHIP ≤ 5 frames** | PCHIP never overshoots (a filled ankle cannot go below the ground). Longer gaps stay missing. |
| Filter | One-Euro (causal) / **zero-lag Butterworth, 4th order effective, Winter's double-pass correction** | Standard in biomechanics; One-Euro kept as a benchmark baseline. Filtering runs on a uniform resampling (VFR). |
| Cut-off | fixed 6–10 Hz / Winter residual analysis / **residual autocorrelation (Challis 1999)** | See below. |

**Cut-off selection benchmark** (synthetic gait-like signals: fundamental 1.2–2 Hz + 3rd and 5th
harmonics, white noise sd 1–8 px, 30 and 60 Hz, 40 signals; error = RMS vs ground truth / noise sd):

| Method | Mean | Worst |
|---|---|---|
| Winter residual analysis | 1.07 | 1.94 |
| No filtering | 0.98 | 1.07 |
| **Residual autocorrelation (Challis 1999)** | **0.75** | **1.06** |
| Oracle (best cut-off in hindsight) | 0.70 | 0.88 |

## Decision
Pipeline `fix_swaps → confidence < 0.3 and spikes removed → PCHIP gaps ≤ 5 frames → Butterworth`
with the cut-off chosen by residual autocorrelation (median over lower-limb coordinates, bounded to
4–15 Hz). Raw keypoints are kept: event detection uses them, not the filtered ones.

Reference: Challis, J. H. (1999). A procedure for the automatic determination of filter cutoff
frequency for the processing of biomechanical data. *Journal of Applied Biomechanics*, 15(3), 303–317.

## Consequences
- `sprintlab clean` writes `<clip>.clean.parquet`; every parameter is recorded in its metadata.
- On the only real clip available (480p, 30 fps, slow treadmill jog) the automatic cut-off hits the
  4 Hz floor for both methods: noise dominates at that resolution. **To re-check on 60 fps sprint
  starts** before trusting it for contact-phase kinematics.
- Zero-lag filtering has edge transients (~0.5 s); clips must start in the still set position.
