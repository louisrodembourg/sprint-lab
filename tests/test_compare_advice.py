import math

import pytest

from sprintlab.advice import MIN_CONFIDENCE, Z_CAP, load_cues, rank_advice
from sprintlab.compare import Reference, aggregate, compare, compare_all
from sprintlab.metrics import start  # noqa: F401
from sprintlab.metrics.core import REGISTRY, MetricValue
from sprintlab.norms import Norm, Population, Source, load_norms


def norm(
    mean: float,
    sd: float,
    n: int = 8,
    cohort: str = "A",
    reliability: str = "medium",
    better: str = "target",
    importance: float = 0.6,
    norm_id: str = "x",
) -> Norm:
    return Norm(
        norm_id=norm_id,
        metric_id="set_trunk_angle",
        mean=mean,
        sd=sd,
        unit="deg",
        population=Population(level="elite", sex="M", n=n, cohort=cohort),
        start_type="blocks",
        method="video",
        source=Source(
            citation=f"Paper {norm_id}", doi="10.1/x", location="Table 1", accessed_via="pdf"
        ),
        definition_match="same",
        better=better,  # type: ignore[arg-type]
        evidence_level="B",
        importance=importance,
        importance_rationale=f"rationale {norm_id}",
        reliability=reliability,  # type: ignore[arg-type]
    )


def value(v: float | None, unc: float = 1.0, conf: float = 0.9) -> MetricValue:
    return MetricValue(
        metric_id="set_trunk_angle", value=v, unit="deg", uncertainty=unc, confidence=conf
    )


def test_same_cohort_is_never_pooled() -> None:
    ref = aggregate(
        [norm(10, 2, norm_id="a", reliability="low"), norm(20, 4, norm_id="b", reliability="high")]
    )
    assert (ref.mean, ref.sd, ref.n, ref.norm_ids) == (20, 4, 8, ("b",))
    assert "not pooled" in ref.note


def test_different_cohorts_are_pooled_with_between_study_spread() -> None:
    ref = aggregate(
        [norm(10, 2, n=10, cohort="A", norm_id="a"), norm(20, 2, n=30, cohort="B", norm_id="b")]
    )
    assert ref.n == 40
    assert ref.mean == pytest.approx(17.5)
    # pooled variance = within (4) + between: (10*7.5² + 30*2.5²)/40 = 18.75
    assert ref.sd == pytest.approx(math.sqrt(4 + 18.75))


def test_conflicting_directions_assert_none() -> None:
    ref = aggregate(
        [
            norm(10, 2, cohort="A", better="higher", norm_id="a"),
            norm(10, 2, cohort="B", better="lower", norm_id="b"),
        ]
    )
    assert ref.better == "target"
    assert "disagree" in ref.note


def test_aggregate_rejects_mixed_or_empty_input() -> None:
    with pytest.raises(ValueError, match="no norm"):
        aggregate([])
    other = norm(1, 1).model_copy(update={"metric_id": "block_time"})
    with pytest.raises(ValueError, match="different metrics"):
        aggregate([norm(1, 1), other])


def test_significance_needs_one_sd_and_the_measurement_uncertainty() -> None:
    ref = aggregate([norm(-19, 4)])
    assert compare(value(None), ref) is None
    within = compare(value(-16), ref)
    assert within is not None
    assert not within.significant
    assert within.reading == "within"
    noisy = compare(value(-13, unc=8), ref)  # 1.5 SD but the measurement is ±8°
    assert noisy is not None
    assert not noisy.significant
    assert "uncertainty" in noisy.reason
    own = compare(value(-13, unc=1), ref, within_sd=7)  # own trial-to-trial variability
    assert own is not None
    assert not own.significant
    assert "variability" in own.reason
    off = compare(value(-10), ref)
    assert off is not None
    assert off.significant
    assert off.deviation == "above"
    assert off.z == pytest.approx(2.25)


def test_only_the_unfavourable_side_is_significant() -> None:
    ref = aggregate([norm(102, 7, better="higher")])
    good = compare(value(125), ref)
    bad = compare(value(80), ref)
    assert good is not None
    assert good.reading == "better"
    assert not good.significant
    assert bad is not None
    assert bad.reading == "worse"
    assert bad.significant
    assert bad.score == pytest.approx(-22 / 7)


def test_every_norm_has_cues_in_both_directions_and_languages() -> None:
    cues = load_cues()
    for metric_id in load_norms():
        assert metric_id in cues.by_metric, metric_id
        for direction in ("above", "below"):
            cue = getattr(cues.by_metric[metric_id], direction)
            assert cue.cue_en
            assert cue.cue_fr
            assert cue.drill_en
            assert cue.drill_fr
        assert cues.evidence_level[metric_id] == "C"  # coaching heuristics, not study findings
    assert set(cues.by_metric) <= set(REGISTRY)


def _ref(metric_id: str, importance: float, reliability: str = "medium") -> Reference:
    return Reference(
        metric_id=metric_id,
        mean=0.0,
        sd=1.0,
        n=8,
        better="target",
        importance=importance,
        importance_rationale="why",
        reliability=reliability,
        norm_ids=("n",),
        sources=("S, Table 1",),  # type: ignore[arg-type]
    )


def test_ranking_formula_and_filters() -> None:
    cues = load_cues()

    def comp(metric_id: str, v: float, importance: float, conf: float, reliability: str = "medium"):
        mv = MetricValue(metric_id=metric_id, value=v, unit="deg", uncertainty=0.1, confidence=conf)
        c = compare(mv, _ref(metric_id, importance, reliability))
        assert c is not None
        return c

    comparisons = [
        comp("set_trunk_angle", 2.0, 0.3, 0.9),  # 2 * 0.3 * 0.765 = 0.459
        comp("set_front_knee_angle", -10.0, 0.3, 0.9),  # z capped at 3 → 3 * 0.3 * 0.765
        comp("set_rear_knee_angle", 5.0, 0.6, 0.2),  # confidence too low → no advice
        comp("set_front_hip_angle", 0.5, 0.9, 0.9),  # within 1 SD → no advice
        comp("set_rear_hip_angle", 4.0, 0.3, 0.9, reliability="low"),  # 3 * 0.3 * 0.45
    ]
    advice = rank_advice(comparisons, cues, "blocks")
    assert [a.metric_id for a in advice] == [
        "set_front_knee_angle",
        "set_trunk_angle",
        "set_rear_hip_angle",
    ]
    first = advice[0]
    assert first.rank == 1
    assert first.z_capped == Z_CAP
    assert first.priority == pytest.approx(3 * 0.3 * 0.9 * 0.85)
    assert first.direction == "below"
    assert first.cue == cues.by_metric["set_front_knee_angle"].below
    assert advice[1].cue == cues.by_metric["set_trunk_angle"].above
    assert advice[2].confidence == pytest.approx(0.45)
    assert all(a.confidence >= MIN_CONFIDENCE for a in advice)


def test_compare_all_skips_unmeasured_and_unnormed_metrics() -> None:
    values = [
        value(-10),
        value(None).model_copy(update={"metric_id": "block_time"}),
        MetricValue(metric_id="unknown", value=1.0, unit="s"),
    ]
    comps = compare_all(values, load_norms())
    assert [c.metric.metric_id for c in comps] == ["set_trunk_angle"]


def test_missing_uncertainty_and_target_on_both_sides() -> None:
    ref = aggregate([norm(-19, 4)])
    no_unc = MetricValue(metric_id="set_trunk_angle", value=-14.0, unit="deg", confidence=0.9)
    c = compare(no_unc, ref)
    assert c is not None
    assert c.significant
    assert c.threshold == 4
    low = compare(value(-28), ref)
    high = compare(value(-10), ref)
    assert low is not None
    assert high is not None
    assert (low.deviation, high.deviation) == ("below", "above")
    assert low.significant
    assert high.significant
    assert low.reading == high.reading == "off target"


def test_disagreeing_sources_do_not_claim_a_direction_in_the_rationale() -> None:
    ref = aggregate(
        [
            norm(10, 2, cohort="A", better="higher", norm_id="a"),
            norm(10, 2, cohort="B", better="lower", norm_id="b"),
        ]
    )
    assert "disagree" in ref.importance_rationale


def test_three_point_start_uses_the_closest_reference_and_says_so() -> None:
    from sprintlab.compare import applicable_norms

    norms = load_norms()
    blocks, moved = applicable_norms(norms, "blocks")
    assert not moved
    assert all(n.start_type == "blocks" for ns in blocks.values() for n in ns)
    three, moved = applicable_norms(norms, "three_point")
    # Three-point references (Dallaire 2023) are native: kept alone, not flagged, never pooled
    # with the block-start norms of the same metric.
    native = {"set_front_knee_angle", "set_rear_knee_angle"}
    assert native <= set(three)
    assert moved == set(three) - native
    for metric in native:
        assert aggregate(three[metric]).start_types == ("three_point",)
    assert "set_trunk_angle" not in three  # still no three-point reference
    assert "reaction_time" not in three
    assert "block_time" not in three  # signal- or force-onset times were not entered
    # Front-leg push and first contacts: the no-block crouch start, never pooled with blocks.
    for metric in ("single_leg_push_time", "contact_time_1", "contact_time_2"):
        assert aggregate(three[metric]).start_types == ("crouch_no_blocks",)
    assert aggregate(three["contact_time_3"]).start_types == ("blocks",)
    block_phase = {m for m in three if REGISTRY[m].phase == "block"}
    assert block_phase == {"single_leg_push_time"}


def test_borrowed_reference_halves_the_priority_not_the_confidence() -> None:
    from sprintlab.advice import TRANSFER_WEIGHT

    cues = load_cues()

    def comp(metric_id: str, v: float, start_types: tuple[str, ...]):
        mv = MetricValue(metric_id=metric_id, value=v, unit="deg", uncertainty=0.1, confidence=0.9)
        ref = _ref(metric_id, 0.3).model_copy(update={"start_types": start_types})
        c = compare(mv, ref)
        assert c is not None
        return c

    comparisons = [
        comp("gc1_trunk_angle_to", 3.0, ("blocks",)),  # 3 * 0.3 * 0.765 * 0.5
        comp("set_front_knee_angle", 2.0, ("three_point",)),  # 2 * 0.3 * 0.765 * 1
    ]
    three = rank_advice(comparisons, cues, "three_point")
    assert [a.metric_id for a in three] == ["set_front_knee_angle", "gc1_trunk_angle_to"]
    borrowed = three[1]
    assert borrowed.transfer_weight == TRANSFER_WEIGHT
    assert borrowed.confidence == pytest.approx(0.9 * 0.85)  # confidence untouched
    assert borrowed.priority == pytest.approx(3 * 0.3 * 0.9 * 0.85 * TRANSFER_WEIGHT)
    assert three[0].transfer_weight == 1.0
    # The same comparisons for a block start: the block reference is native again.
    blocks = rank_advice(comparisons, cues, "blocks")
    assert blocks[0].metric_id == "gc1_trunk_angle_to"
    assert blocks[0].transfer_weight == 1.0
