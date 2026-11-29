"""Angle conventions and sub-frame sampling, matching the reference studies.

Bezodis et al. (2019) and Walker et al. (2021): segment angles are measured **anticlockwise from the
global forward horizontal** in the sagittal plane; joint angles have **extension positive**
(180° = fully extended); thigh separation is the swing-thigh minus the contact-thigh segment angle.
Segment vectors point from the distal to the proximal joint (shank: ankle→knee, thigh: knee→hip,
trunk: mid-hip→mid-shoulder), which reproduces the published orders of magnitude (e.g. trunk -19°
in the set position, thigh separation +102° at first toe-off).
"""

from __future__ import annotations

import numpy as np
import numpy.typing as npt

from sprintlab.geometry.orientation import to_sagittal
from sprintlab.io.keypoints import PoseSequence

FloatArray = npt.NDArray[np.float64]


def point_at(seq: PoseSequence, name: str, t: float, direction: int) -> FloatArray:
    """Sagittal position of a keypoint (or "mid_hip"/"mid_shoulder") at time ``t`` (sub-frame)."""
    if name in ("mid_hip", "mid_shoulder"):
        joint = name.split("_")[1]
        xy = (seq.keypoint(f"left_{joint}") + seq.keypoint(f"right_{joint}")) / 2
    else:
        xy = seq.keypoint(name)
    valid = ~np.isnan(xy[:, 0])
    if valid.sum() < 2 or not seq.t[valid][0] <= t <= seq.t[valid][-1]:
        raise ValueError(f"{name} not available at t={t:.3f}s")
    i = int(np.searchsorted(seq.t, t, side="left"))
    if i < len(seq) and np.isclose(seq.t[i], t, rtol=0.0, atol=1e-9):
        if not valid[i]:
            raise ValueError(f"{name} missing at t={t:.3f}s")
        return to_sagittal(xy[i].astype(np.float64), direction)  # exactly on a frame
    lo, hi = max(i - 1, 0), min(i, len(seq) - 1)
    if not (valid[lo] and valid[hi]):
        raise ValueError(f"{name} missing around t={t:.3f}s")
    p = np.array([np.interp(t, seq.t[valid], xy[valid, d]) for d in range(2)])
    return to_sagittal(p, direction)


def segment_angle(distal: FloatArray, proximal: FloatArray) -> float:
    """Anticlockwise angle (deg, in (-180, 180]) of distal→proximal from the forward horizontal."""
    v = proximal - distal
    return float(np.degrees(np.arctan2(v[1], v[0])))


def joint_angle(proximal: FloatArray, joint: FloatArray, distal: FloatArray) -> float:
    """Included angle at ``joint`` (deg, 0-180): 180° = fully extended."""
    a, b = proximal - joint, distal - joint
    cos = float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))
    return float(np.degrees(np.arccos(np.clip(cos, -1.0, 1.0))))


def wrap_deg(angle: float) -> float:
    """Wrap to (-180, 180]."""
    wrapped = float((angle + 180.0) % 360.0 - 180.0)
    return 180.0 if wrapped == -180.0 else wrapped


def angle_uncertainty(noise_px: float, *lengths_px: float) -> float:
    """± deg from keypoint noise on segment(s) of the given lengths (first-order propagation).

    For one segment of length L with independent noise s on both ends, the direction error is
    about sqrt(2)·s / L rad; for a joint angle the two segments add in quadrature.
    """
    rad = np.sqrt(sum((np.sqrt(2) * noise_px / max(length, 1e-6)) ** 2 for length in lengths_px))
    return float(np.degrees(rad))
