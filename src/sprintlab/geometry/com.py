"""2D whole-body centre of mass from Halpe26 keypoints (de Leva 1996 segment parameters).

Source: de Leva P. (1996). Adjustments to Zatsiorsky-Seluyanov's segment inertia parameters.
J Biomech 29(9):1223-1230, **Table 4, p. 1228** (read in the paper). Segment mass = % of body mass;
CM position = % of the segment length from the *origin* endpoint. Young adult Caucasian
physical-education students (Zatsiorsky et al. 1990a: 100 males, 15 females).

Endpoints mapped to Halpe26 (approximations, see ADR 0015):

- head: vertex → cervicale (Table 4 "alternative endpoints" row; ``head`` → ``neck``);
- trunk: mid-shoulder → mid-hip (alternative row MIDS-MIDH; shoulder and hip keypoints);
- upper arm SJC→EJC, forearm EJC→WJC, thigh HJC→KJC, shank KJC→AJC (alternative row),
  foot heel → toe tip (``heel`` → ``big_toe``);
- hand: Halpe26 has no hand keypoint, so the hand mass (0.61 % / 0.56 %) is put at the wrist.

Masses check: male 6.94 + 43.46 + 2 x (2.71 + 1.62 + 0.61 + 14.16 + 4.33 + 1.37) = 100.0 %.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np
import numpy.typing as npt

from sprintlab.pose.skeleton import INDEX

FloatArray = npt.NDArray[np.float64]
Sex = Literal["M", "F"]


@dataclass(frozen=True)
class Segment:
    name: str
    origin: tuple[str, ...]  # one keypoint, or several averaged (mid-shoulder, mid-hip)
    other: tuple[str, ...]
    mass_pct: dict[Sex, float]
    cm_pct: dict[Sex, float]  # from the origin, % of the origin → other length


def _limb(side: str) -> list[Segment]:
    s = side
    return [
        Segment(f"{s}_upper_arm", (f"{s}_shoulder",), (f"{s}_elbow",),
                {"F": 2.55, "M": 2.71}, {"F": 57.54, "M": 57.72}),
        Segment(f"{s}_forearm", (f"{s}_elbow",), (f"{s}_wrist",),
                {"F": 1.38, "M": 1.62}, {"F": 45.59, "M": 45.74}),
        # no hand keypoints: the hand CM is put at the wrist (cm 0 %)
        Segment(f"{s}_hand", (f"{s}_wrist",), (f"{s}_wrist",),
                {"F": 0.56, "M": 0.61}, {"F": 0.0, "M": 0.0}),
        Segment(f"{s}_thigh", (f"{s}_hip",), (f"{s}_knee",),
                {"F": 14.78, "M": 14.16}, {"F": 36.12, "M": 40.95}),
        Segment(f"{s}_shank", (f"{s}_knee",), (f"{s}_ankle",),
                {"F": 4.81, "M": 4.33}, {"F": 43.52, "M": 43.95}),
        Segment(f"{s}_foot", (f"{s}_heel",), (f"{s}_big_toe",),
                {"F": 1.29, "M": 1.37}, {"F": 40.14, "M": 44.15}),
    ]  # fmt: skip


SEGMENTS: tuple[Segment, ...] = (
    Segment("head", ("head",), ("neck",), {"F": 6.68, "M": 6.94}, {"F": 48.41, "M": 50.02}),
    Segment(
        "trunk",
        ("left_shoulder", "right_shoulder"),
        ("left_hip", "right_hip"),
        {"F": 42.57, "M": 43.46},
        {"F": 37.82, "M": 43.10},
    ),
    *_limb("left"),
    *_limb("right"),
)

#: Below this share of the body mass located on a frame, its CM is not computed.
MIN_MASS_FRACTION = 0.85


def _point(xy: FloatArray, names: tuple[str, ...]) -> FloatArray:
    """Mean of the keypoints ``names`` per frame, NaN where one is missing. Shape (frames, 2)."""
    return np.mean([xy[:, INDEX[n]] for n in names], axis=0)


def body_com(xy: FloatArray, sex: Sex) -> tuple[FloatArray, FloatArray]:
    """Whole-body CM per frame and the share of body mass it rests on.

    ``xy``: (frames, 26, 2) Halpe26 coordinates (any linear unit), NaN where a keypoint is missing.
    A missing segment is left out and the others are renormalised; frames where less than
    ``MIN_MASS_FRACTION`` of the mass is located get NaN.
    """
    frames = xy.shape[0]
    total = np.zeros((frames, 2))
    mass = np.zeros(frames)
    for seg in SEGMENTS:
        a = _point(xy, seg.origin)
        b = _point(xy, seg.other)
        cm = a + (b - a) * (seg.cm_pct[sex] / 100.0)
        ok = np.all(np.isfinite(cm), axis=1)
        m = seg.mass_pct[sex] / 100.0
        total[ok] += cm[ok] * m
        mass[ok] += m
    with np.errstate(invalid="ignore", divide="ignore"):
        com = total / mass[:, None]
    com[mass < MIN_MASS_FRACTION] = np.nan
    return com, mass
