"""Pixel → metre scale of a clip: clicked cones, else the athlete's own segments (ADR 0015).

Cascade (most to least accurate):

1. **Cones** on the near lane line at known distances (capture protocol §3). The image distance
   along the line is fitted against the metres by least squares: the slope is the scale on the cone
   line, the residual says how well the clicks and the "camera perpendicular to the lane"
   assumption hold.
   The athlete runs further from the camera than the cones (``athlete_offset_m``, half a 1.22 m
   lane by default), so with a pinhole camera the scale on the athlete's plane is the cone scale
   x (D + offset) / D, D = camera-to-cone-line distance. Without D the offset is a bias: its size
   at the protocol's 7-9 m distance (0.61 / 8 ≈ 8 %) becomes the uncertainty.
2. **Anthropometric:** the athlete's measured thigh + shank (athlete profile) over the median
   hip-knee-ankle length in pixels. Keypoints are joint centres, the tape measures bony landmarks:
   a judgement-based 10 % uncertainty.

Track markings (tier 2 of the capture protocol) are not implemented yet.
"""

from __future__ import annotations

import math
from typing import Literal

import numpy as np
import numpy.typing as npt
from pydantic import BaseModel, ConfigDict, Field

from sprintlab.io.keypoints import PoseSequence

#: Lane width (World Athletics Technical Rules: 1.22 m ± 0.01 m); the athlete runs mid-lane.
LANE_M = 1.22
#: Uncertainty on where in the lane the athlete runs, and on the taped camera distance (judgement).
OFFSET_UNC_M, DISTANCE_UNC_M = 0.20, 0.20
#: Without the camera distance, the protocol's distance range (7-9 m) gives the bias size.
TYPICAL_DISTANCE_M = 8.0
#: Joint centres vs taped bony landmarks (judgement, ADR 0015).
ANTHROPOMETRIC_UNC = 0.10


class Cone(BaseModel):
    model_config = ConfigDict(frozen=True)

    x: float = Field(description="pixel column in the keypoint image (upright)")
    y: float = Field(description="pixel row, y down")
    distance_m: float = Field(ge=0, description="distance from the start line along the lane")


class CalibrationInput(BaseModel):
    """What the user gives for one session (fixed camera): clicked cones and the camera distance."""

    cones: list[Cone] = Field(min_length=2)
    camera_to_cones_m: float | None = Field(
        default=None, gt=0, description="camera to the cone line (tape, or lanes x 1.22 m)"
    )
    athlete_offset_m: float = Field(
        default=LANE_M / 2, ge=0, description="cone line to the athlete's running line"
    )


class Scale(BaseModel):
    """Metres per pixel on the athlete's plane, with its relative uncertainty and origin."""

    model_config = ConfigDict(frozen=True)

    m_per_px: float = Field(gt=0)
    rel_uncertainty: float = Field(ge=0)
    method: Literal["cones", "cones_no_depth", "anthropometric"]
    residual_m: float | None = None
    detail: str = ""


def from_cones(cal: CalibrationInput) -> Scale:
    """Least-squares scale along the cone line, corrected to the athlete's depth when possible."""
    pts = np.array([[c.x, c.y] for c in cal.cones], dtype=np.float64)
    metres = np.array([c.distance_m for c in cal.cones], dtype=np.float64)
    if np.ptp(metres) <= 0:
        raise ValueError("the cones must be at different distances")
    # Direction of the line through the cones (first principal axis), oriented with the metres.
    centred = pts - pts.mean(axis=0)
    _, _, vt = np.linalg.svd(centred, full_matrices=False)
    axis = vt[0]
    u = centred @ axis
    if np.corrcoef(u, metres)[0, 1] < 0:
        u = -u
    slope, intercept = np.polyfit(metres, u, 1)  # px per metre on the cone line
    if slope <= 0:
        raise ValueError("cone positions do not increase with their distances")
    residual = None
    if len(cal.cones) >= 3:
        pred_m = (u - intercept) / slope
        residual = float(np.sqrt(np.mean((pred_m - metres) ** 2)))
    span = float(np.ptp(metres))
    fit_rel = (residual or 0.0) / span
    m_per_px = 1.0 / float(slope)
    if cal.camera_to_cones_m is None:
        bias = cal.athlete_offset_m / TYPICAL_DISTANCE_M
        rel = math.hypot(fit_rel, bias)
        return Scale(
            m_per_px=m_per_px,
            rel_uncertainty=rel,
            method="cones_no_depth",
            residual_m=residual,
            detail=f"camera distance unknown: up to {bias:.0%} too short, not corrected",
        )
    d = cal.camera_to_cones_m
    depth = (d + cal.athlete_offset_m) / d
    # d(depth)/depth: offset and distance errors on (d + o) / d
    depth_rel = math.hypot(
        OFFSET_UNC_M / (d + cal.athlete_offset_m),
        DISTANCE_UNC_M * (cal.athlete_offset_m / (d * (d + cal.athlete_offset_m))),
    )
    return Scale(
        m_per_px=m_per_px * depth,
        rel_uncertainty=math.hypot(fit_rel, depth_rel),
        method="cones",
        residual_m=residual,
        detail=f"{len(cal.cones)} cones, x{depth:.3f} to the athlete's line",
    )


def _length_stats(
    seq: PoseSequence, a: str, b: str, rows: npt.NDArray[np.bool_]
) -> tuple[float, float]:
    """Median length (px) of segment a-b over ``rows`` and its interquartile range."""
    d = np.linalg.norm(seq.keypoint(a)[rows] - seq.keypoint(b)[rows], axis=1)
    d = d[np.isfinite(d)]
    if d.size < 10:
        raise ValueError(f"{a}-{b} visible on too few frames")
    q1, med, q3 = np.percentile(d, [25, 50, 75])
    return float(med), float(q3 - q1)


#: Shank / thigh length ratio between joint centres (de Leva 1996, Table 4: shank KJC-LMAL,
#: thigh HJC-KJC; males 434.0 / 422.2 mm, females 432.3 / 368.5 mm).
SHANK_TO_THIGH = {"M": 434.0 / 422.2, "F": 432.3 / 368.5}


def leg_length_px(
    seq: PoseSequence, window: tuple[float, float], sex: Literal["M", "F"] = "M"
) -> tuple[float, float, str]:
    """Thigh + shank length (px) in ``window`` (the set position), its relative spread and side.

    The set position is still, with both legs in the sagittal plane and no motion blur. Of the two
    legs, the one whose shank / thigh ratio is closest to de Leva's is used: a misplaced knee or
    ankle keypoint changes that ratio.
    """
    rows = (seq.t >= window[0]) & (seq.t <= window[1])
    legs = []
    for side in ("left", "right"):
        try:
            thigh, thigh_iqr = _length_stats(seq, f"{side}_hip", f"{side}_knee", rows)
            shank, shank_iqr = _length_stats(seq, f"{side}_knee", f"{side}_ankle", rows)
        except ValueError:
            continue
        off = abs(math.log((shank / thigh) / SHANK_TO_THIGH[sex]))
        legs.append((off, thigh + shank, (thigh_iqr + shank_iqr) / (thigh + shank), side))
    if not legs:
        raise ValueError("no leg visible in the set position")
    _, length, spread, side = min(legs)
    return length, spread, side


def from_anthropometry(
    seq: PoseSequence,
    thigh_m: float,
    shank_m: float,
    window: tuple[float, float],
    sex: Literal["M", "F"] = "M",
) -> Scale:
    """Scale from the athlete's taped thigh + shank over their length in pixels (set position)."""
    length_px, spread, side = leg_length_px(seq, window, sex)
    return Scale(
        m_per_px=(thigh_m + shank_m) / length_px,
        rel_uncertainty=max(ANTHROPOMETRIC_UNC, spread),
        method="anthropometric",
        detail=f"thigh + shank from the athlete profile ({side} leg)",
    )
