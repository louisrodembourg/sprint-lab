from __future__ import annotations

import numpy as np
import pytest

from sprintlab.events.synthetic import PX_PER_M, SHANK, THIGH, StartTruth, synthetic_start
from sprintlab.geometry.calibration import (
    CalibrationInput,
    Cone,
    from_anthropometry,
    from_cones,
)


def _project(metres: list[float], d: float, f: float = 1500.0, tilt_deg: float = 0.0) -> list[Cone]:
    """Pinhole camera at distance ``d`` from the cone line, perpendicular to it; image rotated."""
    a = np.radians(tilt_deg)
    cones = []
    for m in metres:
        u = 300.0 + f * m / d
        v = 800.0
        x = 300.0 + (u - 300.0) * np.cos(a) - 0.0 * np.sin(a)
        y = v + (u - 300.0) * np.sin(a)
        cones.append(Cone(x=x, y=y, distance_m=m))
    return cones


def test_cones_give_the_scale_on_the_athletes_line() -> None:
    d, offset, f = 8.0, 0.61, 1500.0
    scale = from_cones(
        CalibrationInput(cones=_project([0, 2, 5, 10], d, f, tilt_deg=2.0), camera_to_cones_m=d)
    )
    # On the athlete's plane (d + offset away) one pixel is (d + offset) / f metres.
    assert scale.m_per_px == pytest.approx((d + offset) / f, rel=1e-6)
    assert scale.method == "cones"
    assert scale.residual_m == pytest.approx(0.0, abs=1e-9)
    assert scale.rel_uncertainty < 0.03


def test_the_five_metre_cone_is_found_from_the_others() -> None:
    # Verification of the plan: fit on 0 m and 10 m, predict the 5 m cone within 5 cm.
    d, f = 8.0, 1500.0
    cones = _project([0, 5, 10], d, f)
    scale = from_cones(CalibrationInput(cones=[cones[0], cones[2]], camera_to_cones_m=d))
    on_line = scale.m_per_px * d / (d + 0.61)  # back to the cone line
    predicted = (cones[1].x - cones[0].x) * on_line
    assert predicted == pytest.approx(5.0, abs=0.05)


def test_clicking_errors_show_in_the_residual() -> None:
    cones = _project([0, 2, 5, 10], 8.0)
    cones[2] = Cone(x=cones[2].x + 30, y=cones[2].y, distance_m=5)  # one click 30 px off (~16 cm)
    scale = from_cones(CalibrationInput(cones=cones, camera_to_cones_m=8.0))
    assert scale.residual_m is not None
    assert 0.05 < scale.residual_m < 0.2
    assert scale.rel_uncertainty > 0.01


def test_without_the_camera_distance_the_scale_is_flagged() -> None:
    scale = from_cones(CalibrationInput(cones=_project([0, 10], 8.0)))
    assert scale.method == "cones_no_depth"
    assert scale.m_per_px == pytest.approx(8.0 / 1500.0, rel=1e-6)  # the cone line, uncorrected
    assert scale.rel_uncertainty == pytest.approx(0.61 / 8.0, rel=1e-6)


def test_bad_cones_are_refused() -> None:
    with pytest.raises(ValueError, match="different distances"):
        from_cones(CalibrationInput(cones=[Cone(x=0, y=0, distance_m=2)] * 2))
    with pytest.raises(ValueError, match="at least 2"):
        CalibrationInput(cones=[Cone(x=0, y=0, distance_m=2)])


def test_anthropometric_scale_from_the_synthetic_athlete() -> None:
    seq = synthetic_start(noise_px=0.5)
    set_position = (0.0, StartTruth().t_move)
    scale = from_anthropometry(seq, THIGH / PX_PER_M, SHANK / PX_PER_M, set_position)
    assert scale.m_per_px == pytest.approx(1 / PX_PER_M, rel=0.03)
    assert scale.method == "anthropometric"


def test_anthropometry_needs_a_visible_leg() -> None:
    seq = synthetic_start()
    with pytest.raises(ValueError, match="no leg visible"):
        from_anthropometry(seq, 0.45, 0.45, (5.0, 6.0))  # window after the clip
