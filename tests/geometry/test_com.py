from __future__ import annotations

import numpy as np
import pytest

from sprintlab.geometry.com import MIN_MASS_FRACTION, SEGMENTS, body_com
from sprintlab.pose.skeleton import HALPE26, INDEX


@pytest.mark.parametrize("sex", ["M", "F"])
def test_masses_sum_to_the_whole_body(sex: str) -> None:
    # de Leva 1996 Table 4: the segment masses add up to 100 % (male check written in the paper's
    # numbers: 6.94 + 43.46 + 2 x 24.80).
    total = sum(s.mass_pct[sex] for s in SEGMENTS)  # type: ignore[index]
    assert total == pytest.approx(100.0, abs=0.05)


def _standing() -> np.ndarray:
    """Upright pose, y up, both sides superimposed (side view): x = 0 on the body axis."""
    y = {
        "head": 1.75, "neck": 1.50, "shoulder": 1.45, "elbow": 1.15, "wrist": 0.90,
        "hip": 0.95, "knee": 0.50, "ankle": 0.08, "heel": 0.02, "big_toe": 0.02,
    }  # fmt: skip
    xy = np.full((1, len(HALPE26), 2), np.nan)
    for name in HALPE26:
        base = name.removeprefix("left_").removeprefix("right_")
        if base in y:
            xy[0, INDEX[name]] = (0.0, y[base])
    for side in ("left", "right"):
        xy[0, INDEX[f"{side}_heel"], 0] = -0.05
        xy[0, INDEX[f"{side}_big_toe"], 0] = 0.20
    return xy


def test_standing_com_is_near_the_hips() -> None:
    com, mass = body_com(_standing(), "M")
    assert mass[0] == pytest.approx(1.0, abs=1e-3)
    # Hand computation with the de Leva percentages and these keypoint heights: ~0.98 m.
    assert com[0, 1] == pytest.approx(0.98, abs=0.03)
    assert abs(com[0, 0]) < 0.01  # only the feet are off the body axis


def test_missing_segments_are_renormalised_or_refused() -> None:
    xy = _standing()
    for name in ("left_heel", "left_big_toe"):  # far foot hidden: 1.37 % of the mass
        xy[0, INDEX[name]] = np.nan
    com, mass = body_com(xy, "M")
    assert mass[0] == pytest.approx(1 - 0.0137, abs=1e-4)
    assert np.isfinite(com[0]).all()
    for name in ("left_hip", "right_hip"):  # no hips: trunk and thighs lost
        xy[0, INDEX[name]] = np.nan
    com, mass = body_com(xy, "M")
    assert mass[0] < MIN_MASS_FRACTION
    assert np.isnan(com[0]).all()
