# 0001 — Pose estimation model

- **Status:** Accepted (provisional — to be confirmed by the Phase 1 benchmark)
- **Date:** 2026-11-28

## Context
Metrics depend on lower-limb keypoints, including the **feet** (heel, toe) for contact detection, shin
angle and foot placement. Input: 60 fps HD phone video, side view, strong motion blur during block exit,
extreme flexed posture in the set position. Runs offline on an Apple M3 Pro (no CUDA). The repo is public.

## Options
| Option | Pros | Cons |
|---|---|---|
| RTMPose (Halpe26) via `rtmlib` 0.0.16 (Aug 2026) | Body + feet keypoints (heel, big/small toe); ONNX Runtime (CPU/CoreML) without mmcv; Apache-2.0; used by Sports2D / Pose2Sim | Weights formerly on OpenMMLab servers (now mirrored on Hugging Face) → pin by URL + SHA-256 |
| Ultralytics YOLO26-pose (Jan 2026) | Fast single-stage detection + pose | COCO-17, **no feet**; **AGPL-3.0** |
| MediaPipe Pose Landmarker (heavy) | 33 landmarks incl. heel and foot index; easy to use | Weaker on blur and atypical postures (expected; to measure) |

## Decision
RTMPose (Halpe26, -m and -x sizes) through rtmlib as the default. MediaPipe and YOLO26 are implemented
as adapters **for benchmarking only**; YOLO26 stays an optional extra because of its licence. The final
choice is confirmed by `benchmark-pose-model` on our hand-annotated frames (PCK, per-joint px error, fps, blur robustness).

## Consequences
- A common keypoint schema + adapter layer (`sprintlab.pose`) so models are swappable.
- Model weights are downloaded, cached outside git and verified by hash.
- Fine-tuning on sprint frames is deferred to Phase 4 if the benchmark shows foot errors are limiting.

## Implementation notes (PR 2, 2026-11-28)
- **Weights source:** pinned to commit `cd4d709` of the Hugging Face mirror `Tau-J/RTMPose`
  (rtmlib author, Apache-2.0) with SHA-256 checks; the OpenMMLab server still answers but is not relied on.
- **Runtime: CPU only.** The onnxruntime CoreML provider was tested on the M3 Pro and rejected: the
  YOLOX detector fails to load and RTMPose returns keypoints off by up to 583 px versus CPU.
- **Speed (CPU, RTMPose-m + YOLOX-m, 854×480):** ~4.4 frames/s end to end; the detector dominates
  (≈ 200 ms vs ≈ 30 ms for pose). Detecting every *n*-th frame is the next optimisation, to be
  measured in the benchmark.
- **Athlete selection:** IoU tracks scored by presence × size × motion of *confident* keypoints ×
  mean confidence, with a penalty for boxes cut by the image border, then stitched across detection
  gaps. Validated on a CC-BY treadmill clip where a larger static observer is in the foreground.
- **Known limitation:** left/right leg swaps in side view (visible on overlays); handled in PR 3.
