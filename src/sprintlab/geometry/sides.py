"""Fix left/right label swaps of the limbs.

In side view a pose model regularly swaps the labels of the two legs (or arms) from one frame to the
next, especially when the limbs cross. A swapped frame turns a smooth knee trajectory into a jump
and corrupts every metric. Correction in two steps:

1. **Continuity:** walk through the frames and, for each limb pair, swap the labels only when the
   swapped assignment is *clearly* closer to where each chain was predicted to be
   (constant-velocity extrapolation of the two previous frames). When the limbs cross, both
   assignments are nearly equivalent: the model's labels are kept, because a wrong decision there
   would propagate to every following frame (observed on real footage before this margin existed).
2. **Identity:** the chain the model labelled ``left`` on most frames is called left.
   The model is right most of the time; it is the frame-to-frame consistency that it lacks.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
import numpy.typing as npt

from sprintlab.io.keypoints import PoseSequence

FloatArray = npt.NDArray[np.float64]

LIMBS: dict[str, tuple[str, ...]] = {
    "leg": ("hip", "knee", "ankle", "heel", "big_toe", "small_toe"),
    "arm": ("shoulder", "elbow", "wrist"),
}
#: A swap needs the flipped cost to be below this fraction of the kept cost...
SWAP_RATIO = 0.5
#: After this many frames without both chains, the prediction is reset (labels kept).
MAX_PREDICTION_GAP = 2
#: ...and an absolute improvement of at least this fraction of body height per decision joint.
SWAP_MIN_GAIN = 0.1
#: Joints used to decide swaps (distal joints move the most and are the most swap-prone).
DECISION_JOINTS: dict[str, tuple[str, ...]] = {
    "leg": ("knee", "ankle", "heel", "big_toe"),
    "arm": ("elbow", "wrist"),
}


@dataclass(frozen=True, slots=True)
class SwapReport:
    limb: str
    swapped_frames: int
    detected_frames: int


def _chain_indices(seq: PoseSequence, side: str, joints: tuple[str, ...]) -> npt.NDArray[np.intp]:
    return np.array([seq.keypoint_names.index(f"{side}_{j}") for j in joints], dtype=np.intp)


def _swap_mask(seq: PoseSequence, limb: str) -> npt.NDArray[np.bool_]:
    """Per frame: True if the left/right labels of ``limb`` must be exchanged."""
    joints = DECISION_JOINTS[limb]
    li = _chain_indices(seq, "left", joints)
    ri = _chain_indices(seq, "right", joints)
    n = len(seq)
    swap = np.zeros(n, dtype=bool)
    # aligned (frame, chain A, chain B) of the last frames used
    history: list[tuple[int, FloatArray, FloatArray]] = []
    heights = seq.bbox[:, 3] - seq.bbox[:, 1]
    for i in range(n):
        a, b = seq.xy[i, li], seq.xy[i, ri]
        if np.isnan(a).all() or np.isnan(b).all():
            continue
        if history and i - history[-1][0] > MAX_PREDICTION_GAP:
            history = []  # too long without data: keep the model's labels and restart
        if not history:
            history.append((i, a, b))
            continue
        f1, pa, pb = history[-1]
        if len(history) >= 2:  # constant-velocity prediction scaled by the elapsed frames
            f0, qa, qb = history[-2]
            k = (i - f1) / (f1 - f0)
            pa, pb = pa + k * (pa - qa), pb + k * (pb - qb)
        keep = np.nansum(np.linalg.norm(a - pa, axis=1)) + np.nansum(np.linalg.norm(b - pb, axis=1))
        flip = np.nansum(np.linalg.norm(b - pa, axis=1)) + np.nansum(np.linalg.norm(a - pb, axis=1))
        min_gain = SWAP_MIN_GAIN * heights[i] * len(joints)
        if flip < SWAP_RATIO * keep and keep - flip > min_gain:
            swap[i] = True
            a, b = b, a
        history = [*history[-1:], (i, a, b)]
    # Identity: if most frames were swapped, chain A is really the model's "right" chain.
    detected = ~np.isnan(seq.bbox[:, 0])
    if swap[detected].mean() > 0.5:
        swap[detected] = ~swap[detected]
    return swap


def fix_swaps(seq: PoseSequence) -> tuple[PoseSequence, list[SwapReport]]:
    """Return a copy of ``seq`` with consistent left/right labels for legs and arms."""
    xy, conf = seq.xy.copy(), seq.conf.copy()
    reports = []
    for limb, joints in LIMBS.items():
        mask = _swap_mask(seq, limb)
        li = _chain_indices(seq, "left", joints)
        ri = _chain_indices(seq, "right", joints)
        rows = np.flatnonzero(mask)
        for arr in (xy, conf):
            left = arr[np.ix_(rows, li)].copy()
            arr[np.ix_(rows, li)] = arr[np.ix_(rows, ri)]
            arr[np.ix_(rows, ri)] = left
        reports.append(SwapReport(limb, int(mask.sum()), int(seq.detected.sum())))
    meta = {**seq.meta, "side_swaps": {r.limb: r.swapped_frames for r in reports}}
    return replace(seq, xy=xy, conf=conf, meta=meta), reports
