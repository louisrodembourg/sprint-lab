"""Distances and speed on the synthetic start, whose foot positions are known exactly."""

from __future__ import annotations

import itertools
from dataclasses import replace

import numpy as np
import pytest

from sprintlab.events.pipeline import detect_events
from sprintlab.events.synthetic import PX_PER_M, SHANK, THIGH, H, StartTruth, synthetic_start
from sprintlab.geometry.calibration import CalibrationInput, Cone
from sprintlab.io.athlete import AthleteProfile, SegmentLengths
from sprintlab.io.keypoints import PoseSequence
from sprintlab.metrics.core import REGISTRY, MetricValue
from sprintlab.metrics.pipeline import compute_metrics

TRUTH = StartTruth()
FPS = 60.0


def _cones() -> CalibrationInput:
    # Cones drawn at exactly PX_PER_M pixels per metre, on the athlete's own line (offset 0):
    # the scale is known exactly.
    return CalibrationInput(
        cones=[Cone(x=100 + m * PX_PER_M, y=430, distance_m=m) for m in (0, 2, 5)],
        camera_to_cones_m=8.0,
        athlete_offset_m=0.0,
    )


def _values(raw: PoseSequence, **kwargs: object) -> dict[str, MetricValue]:
    values, _, _ = compute_metrics(raw, detect_events(raw), **kwargs)  # type: ignore[arg-type]
    return {v.metric_id: v for v in values}


def _true_steps(direction: int) -> list[float]:
    """Foot travel between supports in metres, from the generator's own formulas."""
    x0 = 150.0 if direction > 0 else 650.0
    # toes land at hip(frame of touchdown) + 0.05 H; the front toe starts at x0 + 0.30 H
    frames = [min(round(td * FPS), 10**6) / FPS for _, td, _ in TRUTH.contacts]
    hip = [
        x0 + direction * (0.35 * H + 0.5 * 5.0 * PX_PER_M * max(t - TRUTH.t_move, 0) ** 2)
        for t in frames
    ]
    toes = [x0 + direction * 0.30 * H] + [h + direction * 0.05 * H for h in hip]
    return [abs(b - a) / PX_PER_M for a, b in itertools.pairwise(toes)]


@pytest.mark.parametrize("direction", [1, -1])
def test_step_lengths_with_cones(direction: int) -> None:
    raw = synthetic_start(direction=direction, noise_px=0.5)
    v = _values(raw, calibration=_cones())
    for k, true in enumerate(_true_steps(direction), start=1):
        m = v[f"step_length_{k}"]
        # 2 cm: foot noise (0.5 px ≈ 3 mm) plus the foot still settling at the detected touchdown.
        assert m.value == pytest.approx(true, abs=0.02), (k, m)
        assert m.unit == "m"
        assert m.uncertainty is not None
        assert 0 < m.uncertainty < 0.05
        leg_m = (THIGH + SHANK) / PX_PER_M
        assert v[f"step_length_{k}_ratio"].value == pytest.approx(true / leg_m, rel=0.05)


def test_without_calibration_ratios_only_and_not_counted_missing() -> None:
    raw = synthetic_start(noise_px=0.5)
    v = _values(raw)
    assert v["step_length_2"].value is None
    assert "no calibration" in v["step_length_2"].note
    assert v["step_length_2_ratio"].value is not None
    assert REGISTRY["step_length_2"].needs_scale
    assert not REGISTRY["step_length_2_ratio"].needs_scale


def test_athlete_profile_gives_an_anthropometric_scale() -> None:
    raw = synthetic_start(noise_px=0.5)
    athlete = AthleteProfile(
        name="test",
        sex="M",
        height=1.8,
        mass_kg=75,
        segments=SegmentLengths(thigh=THIGH / PX_PER_M, shank=SHANK / PX_PER_M),
    )
    v = _values(raw, athlete=athlete)
    m = v["step_length_2"]
    assert m.value == pytest.approx(_true_steps(1)[1], rel=0.05)
    assert "anthropometric" in m.note
    assert m.confidence < v["step_length_2_ratio"].confidence  # scale tier lowers confidence


def test_touchdown_distance_sign() -> None:
    v = _values(synthetic_start(noise_px=0.5), calibration=_cones())
    for k in (1, 2):
        m = v[f"touchdown_distance_{k}"]
        assert m.value is not None
        # The synthetic foot centre lands ~2.5 cm behind the hips and the forward-leaning trunk
        # puts the CM well ahead of them: the foot is behind the CM (negative).
        assert -0.40 < m.value < 0.0


def test_com_speed_follows_a_known_added_speed() -> None:
    raw = synthetic_start(noise_px=0.3)
    events = detect_events(raw)
    added = 2.0  # m/s, every keypoint (feet included, so the same events are reused)
    shifted = replace(raw, xy=raw.xy + np.stack([raw.t * added * PX_PER_M, 0 * raw.t], 1)[:, None])

    def speed(seq: PoseSequence) -> float:
        values, _, _ = compute_metrics(seq, events, calibration=_cones())
        (v,) = [m for m in values if m.metric_id == "com_speed_front_foot_off"]
        assert v.value is not None
        assert v.unit == "m/s"
        return v.value

    base = speed(raw)
    assert speed(shifted) - base == pytest.approx(added, abs=0.02)  # rounding to 0.01 m/s
    # The synthetic hips move at 5 m/s² x (t_front_off - t_move) = 1.9 m/s when the front foot
    # leaves: the whole-body CM is slower (the rear leg and arms lag behind).
    assert 1.0 < base < 2.2


def test_hidden_foot_gives_no_value_with_a_reason() -> None:
    raw = synthetic_start(noise_px=0.5)
    xy = raw.xy.copy()
    td = TRUTH.contacts[1][1]
    rows = np.abs(raw.t - td) < 0.1
    side = "left" if TRUTH.contacts[1][0] == "front" else "right"
    for part in ("heel", "big_toe"):
        xy[rows, raw.keypoint_names.index(f"{side}_{part}")] = np.nan
    v = _values(replace(raw, xy=xy), calibration=_cones())
    assert v["step_length_2"].value is None
    assert v["step_length_2"].note
