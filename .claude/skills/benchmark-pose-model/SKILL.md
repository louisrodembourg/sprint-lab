---
name: benchmark-pose-model
description: Evaluate a pose-estimation model (RTMPose, MediaPipe, YOLO-pose, ViTPose, a fine-tuned model, a new smoothing filter, etc.) on Sprint Lab's hand-annotated sprint frames with a fixed protocol — PCK and pixel error on hips, knees, ankles, heels and toes, speed on the M3, robustness to motion blur — and publish comparable results in docs/benchmarks/. Use this whenever the user wants to compare, choose, swap or validate a pose model or a keypoint post-processing step.
---

# Benchmark a pose model

The choice of pose model is the foundation of every metric, so it must be decided on numbers measured on
*our* data (side-view sprint starts, blur, crouched set position), not on COCO leaderboards. The protocol
is fixed so that runs months apart remain comparable.

## Protocol
1. **Dataset:** ground truth in `data/annotations/` (COCO keypoints JSON, Halpe26 names; images stay local). Record the dataset version (hash of the annotation file). Splits: `own` (user's videos) and `elite`; tags per frame: `phase` (set / block_exit / steps), `blur` (low / high), `side` (camera-side limb visible / occluded).
2. **Model:** adapter in `sprintlab.pose`; record model name, size, input resolution, runtime (ONNX CPU / CoreML), weights URL + SHA-256, library version.
3. **Run:** `uv run sprintlab benchmark --model <name> [--filter <name>]` with fixed seed.
4. **Metrics:**
   - PCK@0.05 and PCK@0.1, threshold normalised by torso length (hip–shoulder distance) of the annotated frame
   - Mean and median pixel error per joint: hip, knee, ankle, heel, big toe (left/right, camera-side vs far-side)
   - Detection rate (frames with the athlete found) and mean confidence on correct vs wrong keypoints (is confidence calibrated?)
   - Speed: frames per second on the M3 Pro (warm-up excluded), end-to-end detector + pose
   - Blur robustness: metrics on the `blur=high` subset and with synthetic motion blur (horizontal kernels 5/9/15 px)
5. **Write results:** `docs/benchmarks/results/<YYYY-MM-DD>-<model>.json` including git hash, versions, dataset hash, and all metrics; then regenerate `docs/benchmarks/README.md` table (`uv run sprintlab benchmark --report`).

## Interpreting
- Compare per joint and per subset, not only the global PCK — feet on blurred frames matter most for contact detection.
- State the uncertainty: with ~150 frames, report bootstrap 95% CIs; do not call a 1-point PCK difference a win.
- If the decision changes, update ADR 0001 via the `decision-record` skill.

## Done when
- A result JSON exists for the model, the README table is regenerated, and a 3–5 line conclusion (what is better/worse, on which joints/subsets) is written under the table.
