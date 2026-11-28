"""Running direction, camera side, front leg and the sagittal reference frame.

Image coordinates are pixels with y pointing down. The sagittal frame used by every metric has
X along the running direction and Y pointing up, so that angles mean the same thing whether the
athlete runs to the left or to the right of the image.

Camera side: an athlete running towards image-right shows their **right** side to the camera
(forward x up = towards the viewer); running towards image-left shows the left side.
"""

from __future__ import annotations

from enum import StrEnum

import numpy as np
import numpy.typing as npt

from sprintlab.io.keypoints import PoseSequence

FloatArray = npt.NDArray[np.float64]


class Side(StrEnum):
    LEFT = "left"
    RIGHT = "right"

    @property
    def other(self) -> Side:
        return Side.RIGHT if self is Side.LEFT else Side.LEFT


def mid_hip(seq: PoseSequence) -> FloatArray:
    """(N, 2) mid-point of the hips (NaN where unknown)."""
    out: FloatArray = (seq.keypoint("left_hip") + seq.keypoint("right_hip")) / 2
    return out


def facing_direction(seq: PoseSequence, min_conf: float = 0.5) -> int | None:
    """+1 / -1 from foot orientation (toe in front of heel), None if feet are not reliable.

    Works without horizontal travel (blocks, treadmill), unlike net displacement.
    """
    votes = []
    for side in ("left", "right"):
        toe, heel = seq.keypoint(f"{side}_big_toe"), seq.keypoint(f"{side}_heel")
        names = seq.keypoint_names
        ok = (seq.conf[:, names.index(f"{side}_big_toe")] >= min_conf) & (
            seq.conf[:, names.index(f"{side}_heel")] >= min_conf
        )
        votes.append(np.sign(toe[ok, 0] - heel[ok, 0]))
    signs = np.concatenate(votes)
    signs = signs[signs != 0]
    if signs.size < 10:
        return None
    share = float(np.mean(signs > 0))
    if 0.3 < share < 0.7:  # feet disagree: not conclusive
        return None
    return 1 if share >= 0.7 else -1


def running_direction(seq: PoseSequence) -> int:
    """+1 if the athlete runs/faces towards image-right, -1 towards image-left.

    Foot orientation is used first (valid in the blocks and on a treadmill); otherwise the net
    horizontal displacement of the mid-hip over the clip.
    """
    facing = facing_direction(seq)
    if facing is not None:
        return facing
    x = mid_hip(seq)[:, 0]
    valid = np.flatnonzero(~np.isnan(x))
    if valid.size < 2:
        raise ValueError("not enough detected frames to find the running direction")
    k = max(1, valid.size // 10)
    start, end = np.median(x[valid[:k]]), np.median(x[valid[-k:]])
    if abs(end - start) < 1e-6:
        raise ValueError("the athlete does not move horizontally: direction undetermined")
    return 1 if end > start else -1


def camera_side(direction: int) -> Side:
    """Body side facing the camera for a given running direction (see module docstring)."""
    return Side.RIGHT if direction > 0 else Side.LEFT


def to_sagittal(xy: FloatArray, direction: int) -> FloatArray:
    """Image pixels -> sagittal frame (X forward, Y up), still in pixels; works on (..., 2)."""
    out = np.empty_like(xy, dtype=np.float64)
    out[..., 0] = direction * xy[..., 0]
    out[..., 1] = -xy[..., 1]
    return out


def front_leg(seq: PoseSequence, frames: npt.NDArray[np.int64], direction: int) -> Side:
    """Leg whose ankle is further forward over ``frames`` (e.g. the set position window)."""
    fwd = {}
    for side in Side:
        ankle = to_sagittal(seq.keypoint(f"{side}_ankle")[frames], direction)[:, 0]
        if np.isnan(ankle).all():
            raise ValueError(f"{side} ankle not detected in the given frames")
        fwd[side] = float(np.nanmedian(ankle))
    return Side.LEFT if fwd[Side.LEFT] > fwd[Side.RIGHT] else Side.RIGHT
