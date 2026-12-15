from __future__ import annotations

import math

import numpy as np
import pytest

from sprintlab.compare import compare
from sprintlab.metrics.core import MetricValue
from sprintlab.norms import StartType
from sprintlab.report.model import Report
from sprintlab.session import (
    MIN_STARTS,
    Start,
    StartTypeSummary,
    summarise,
    variability,
    within_sd,
)


def _report(
    values: dict[str, float | None],
    verdict: str = "ok",
    start_type: StartType = "three_point",
    confidence: float = 0.8,
) -> Report:
    return Report.model_validate(
        {
            "generated_at": "2026-12-01T00:00:00+00:00",
            "sprintlab_version": "test",
            "video": "start.mov",
            "verdict": verdict,
            "start_type": start_type,
            "metrics": [
                MetricValue(
                    metric_id=k, value=v, unit="s", uncertainty=0.008, confidence=confidence
                ).model_dump()
                for k, v in values.items()
            ],
        }
    )


def _summary(starts: list[Start]) -> StartTypeSummary:
    (only,) = summarise(starts)
    return only


def test_weir_minimal_difference_example() -> None:
    # Weir 2005, p. 239: SEM 7.6 kg -> MD = 7.6 x 1.96 x sqrt(2) = 21.07 kg.
    assert 7.6 * 1.96 * math.sqrt(2) == pytest.approx(21.07, abs=0.01)


def test_known_noise_is_recovered() -> None:
    rng = np.random.default_rng(3)
    true_sd = 0.010
    values = [float(v) for v in 0.200 + rng.normal(0, true_sd, 400)]
    m = variability(values, "s", "contact_time_1")
    assert m.sd == pytest.approx(true_sd, rel=0.1)
    assert m.minimal_difference == pytest.approx(m.sd * 1.96 * math.sqrt(2))
    assert m.cv == pytest.approx(m.sd / m.mean)
    assert not m.trend


def test_fatigue_trend_is_flagged() -> None:
    m = variability([0.180, 0.186, 0.191, 0.197, 0.204], "s", "contact_time_1")
    assert m.trend
    assert m.trend_per_start == pytest.approx(0.0059, abs=5e-4)


def test_summary_uses_conclusive_confident_values_only() -> None:
    starts = [
        Start("s1", _report({"contact_time_1": 0.20, "flight_time_1": 0.05})),
        Start("s2", _report({"contact_time_1": 0.21, "flight_time_1": None})),
        Start("s3", _report({"contact_time_1": 0.19, "flight_time_1": 0.06})),
        Start("s4", _report({"contact_time_1": 0.50}, verdict="inconclusive")),
        Start("s5", _report({"contact_time_1": 0.20, "flight_time_1": 0.07}, confidence=0.1)),
    ]
    s = _summary(starts)
    assert s.starts == ["s1", "s2", "s3", "s5"]
    assert s.left_out == ["s4"]
    by_id = {m.metric_id: m for m in s.metrics}
    # flight_time_1: measured in s1 and s3 only (None in s2, low confidence in s5) -> left out
    assert set(by_id) == {"contact_time_1"}
    assert by_id["contact_time_1"].n == 3
    assert by_id["contact_time_1"].values == [0.20, 0.21, 0.19, None]
    assert s.typical_start == "s1"
    assert within_sd(s) == {"contact_time_1": pytest.approx(0.01)}


def test_too_few_starts_says_why() -> None:
    s = _summary([Start("a", _report({"contact_time_1": 0.2})) for _ in range(MIN_STARTS - 1)])
    assert s.metrics == []
    assert s.typical_start is None
    assert "at least 3" in s.note
    with pytest.raises(ValueError, match="need 3"):
        variability([0.2, None, 0.3], "s", "x")


def test_start_types_are_never_mixed() -> None:
    starts = [
        Start(f"b{i}", _report({"contact_time_1": 0.2}, start_type="blocks")) for i in range(3)
    ]
    starts += [Start(f"t{i}", _report({"contact_time_1": 0.3})) for i in range(3)]
    blocks, three = summarise(starts)
    assert (blocks.start_type, three.start_type) == ("blocks", "three_point")
    assert three.starts == ["t0", "t1", "t2"]


def test_own_variability_raises_the_significance_threshold() -> None:
    from sprintlab.compare import Reference

    ref = Reference(
        metric_id="contact_time_1",
        mean=0.20,
        sd=0.01,
        n=8,
        better="lower",
        importance=0.5,
        importance_rationale="test",
        reliability="high",
        norm_ids=("x",),
        sources=("x",),
    )
    value = MetricValue(metric_id="contact_time_1", value=0.225, unit="s", uncertainty=0.008)
    plain = compare(value, ref)
    assert plain is not None
    assert plain.significant
    # the own SD already contains the measurement noise: the larger of the two, not their sum
    edge = compare(value, ref, within_sd=0.024)
    assert edge is not None
    assert edge.threshold == pytest.approx(0.024)
    assert edge.significant
    noisy = compare(value, ref, within_sd=0.03)
    assert noisy is not None
    assert not noisy.significant
    assert "own variability" in noisy.reason


def test_still_significant_ignores_unreliable_values() -> None:
    from sprintlab.session import still_significant

    far = 0.30  # far above every contact-time reference
    sure = _report({"contact_time_1": far})
    unsure = _report({"contact_time_1": far}, confidence=0.1)
    assert still_significant(sure, {"contact_time_1": 0.001}) == ["contact_time_1"]
    assert still_significant(unsure, {"contact_time_1": 0.001}) == []


def test_low_confidence_values_are_left_out_and_said_so() -> None:
    starts = [
        Start(
            label=str(i),
            report=_report({"contact_time_1": 0.17 + i / 100, "block_time": 0.5 + i / 100}),
        )
        for i in range(3)
    ]
    for start in starts:  # contacts filmed at 30 fps: confidence 0.25 (ADR 0019)
        start.report.metrics[0] = start.report.metrics[0].model_copy(update={"confidence": 0.25})
    s = _summary(starts)
    assert [m.metric_id for m in s.metrics] == ["block_time"]
    assert s.note == "low-confidence values left out: contact_time_1"
