"""Compare measured metrics with the elite literature norms (ADR 0007).

Norms of the **same cohort** (the same athletes reported in two papers) are never pooled as
independent samples: the most reliable one is kept. Norms of different cohorts are pooled with an
``n``-weighted mean and a pooled SD that includes the spread between the study means.

A deviation is **significant** only if it exceeds both one elite SD and the measurement
uncertainty (and, when known, the athlete's own trial-to-trial variability): smaller differences
cannot be told apart from noise or from normal elite variation.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict

from sprintlab.metrics import start  # noqa: F401  (registers the metric phases)
from sprintlab.metrics.core import REGISTRY, MetricValue
from sprintlab.norms import Norm, NormStartType, StartType

Better = Literal["higher", "lower", "target"]
Reliability = Literal["high", "medium", "low"]
_RELIABILITY_RANK = {"high": 2, "medium": 1, "low": 0}


class Reference(BaseModel):
    """Elite reference of one metric, possibly aggregated over several norms."""

    model_config = ConfigDict(frozen=True)

    metric_id: str
    mean: float
    sd: float
    n: int
    better: Better
    importance: float
    importance_rationale: str
    reliability: Reliability
    norm_ids: tuple[str, ...]
    sources: tuple[str, ...]
    start_types: tuple[NormStartType, ...] = ("blocks",)
    note: str = ""


def _cohort_best(norms: Sequence[Norm]) -> Norm:
    return max(norms, key=lambda n: (_RELIABILITY_RANK[n.reliability], n.population.n))


def aggregate(norms: Sequence[Norm]) -> Reference:
    """One reference from the norms of a metric (same cohort → best one; cohorts → pooled)."""
    if not norms:
        raise ValueError("no norm to aggregate")
    metric_ids = {n.metric_id for n in norms}
    if len(metric_ids) != 1:
        raise ValueError(f"norms of different metrics: {sorted(metric_ids)}")
    by_cohort: dict[str, list[Norm]] = {}
    for n in norms:
        by_cohort.setdefault(n.population.cohort, []).append(n)
    kept = [_cohort_best(group) for group in by_cohort.values()]
    dropped = len(norms) - len(kept)
    note = f"{dropped} norm(s) on an already counted cohort not pooled" if dropped else ""

    total = sum(n.population.n for n in kept)
    mean = sum(n.mean * n.population.n for n in kept) / total
    # Pooled variance of the union of the samples: within-study + between-study spread.
    var = sum(n.population.n * (n.sd**2 + (n.mean - mean) ** 2) for n in kept) / total
    directions = {n.better for n in kept}
    better: Better = kept[0].better if len(directions) == 1 else "target"
    if len(directions) > 1:
        note = "; ".join(filter(None, [note, "sources disagree on the direction: none asserted"]))
    lead = max(kept, key=lambda n: n.importance)
    return Reference(
        metric_id=kept[0].metric_id,
        mean=mean,
        sd=math.sqrt(var),
        n=total,
        better=better,
        importance=lead.importance if better != "target" else min(n.importance for n in kept),
        importance_rationale=(
            lead.importance_rationale.strip()
            if better != "target" or len(directions) == 1
            else "The sources disagree on which side is better; descriptive reference only."
        ),
        reliability=min((n.reliability for n in kept), key=lambda r: _RELIABILITY_RANK[r]),
        norm_ids=tuple(n.norm_id for n in kept),
        sources=tuple(f"{n.source.citation}, {n.source.location}" for n in kept),
        start_types=tuple(sorted({n.start_type for n in kept})),
        note=note,
    )


class Comparison(BaseModel):
    """A measured value against its elite reference."""

    model_config = ConfigDict(frozen=True)

    metric: MetricValue
    reference: Reference
    z: float
    #: oriented score: >0 better / <0 worse for a direction; |z| for a target
    score: float
    reading: Literal["better", "worse", "within", "off target"]
    deviation: Literal["above", "below"]
    significant: bool
    threshold: float
    reason: str


def compare(
    value: MetricValue, reference: Reference, within_sd: float | None = None
) -> Comparison | None:
    """``value`` against ``reference``; ``None`` if the metric could not be measured."""
    if value.value is None:
        return None
    diff = value.value - reference.mean
    z = diff / reference.sd
    if reference.better == "target":
        score = abs(z)
        reading: Literal["better", "worse", "within", "off target"] = (
            "within" if abs(z) <= 1 else "off target"
        )
    else:
        score = z if reference.better == "higher" else -z
        reading = "better" if score >= 0 else "worse"
    # The SD of the athlete's own starts already contains the measurement noise (ADR 0014):
    # take the larger of the two, never their sum.
    noise = max(value.uncertainty or 0.0, within_sd or 0.0)
    threshold = max(reference.sd, noise)
    exceeds = abs(diff) > threshold
    if not exceeds:
        reason = (
            "within 1 elite SD"
            if abs(diff) <= reference.sd
            else "smaller than the measurement uncertainty"
            + (" and own variability" if within_sd else "")
        )
    elif reading == "better":
        reason = "on the side associated with better performance"
    else:
        reason = "beyond 1 elite SD and the measurement uncertainty"
    return Comparison(
        metric=value,
        reference=reference,
        z=z,
        score=score,
        reading=reading,
        deviation="above" if diff > 0 else "below",
        significant=exceeds and reading != "better",
        threshold=threshold,
        reason=reason,
    )


#: Phases whose block-start references are still shown for a three-point start (with a caveat):
#: the set posture and the push differ (no pedals, one hand down), the first steps much less.
TRANSFERABLE_PHASES = frozenset({"step_1", "step_2", "step_3", "step_4"})


def applicable_norms(
    norms: Mapping[str, Sequence[Norm]], start_type: StartType
) -> tuple[dict[str, list[Norm]], set[str]]:
    """Norms usable for a ``start_type`` clip, and the metrics whose norms are from another start.

    Norms of the same start are always kept, alone. For a three-point start without such a norm,
    the closest proxy is used, flagged as transferred: first a crouch start without blocks (any
    phase), else block-start norms for the first steps only (``TRANSFERABLE_PHASES``). Metrics left
    without norm (set-position angles, reaction time…) are measured and shown, never compared.
    """
    kept: dict[str, list[Norm]] = {}
    transferred: set[str] = set()
    for metric_id, ns in norms.items():
        same = [n for n in ns if n.start_type == start_type]
        if same:
            kept[metric_id] = same
            continue
        if start_type != "three_point":
            continue
        crouch = [n for n in ns if n.start_type == "crouch_no_blocks"]
        spec = REGISTRY.get(metric_id)
        blocks = [n for n in ns if n.start_type == "blocks"]
        if crouch:
            kept[metric_id] = crouch
        elif blocks and spec is not None and spec.phase in TRANSFERABLE_PHASES:
            kept[metric_id] = blocks
        else:
            continue
        transferred.add(metric_id)
    return kept, transferred


def compare_all(
    values: Sequence[MetricValue],
    norms: Mapping[str, Sequence[Norm]],
    within_sd: Mapping[str, float] | None = None,
) -> list[Comparison]:
    """Every measured metric that has a norm, against its aggregated reference."""
    out = []
    for v in values:
        refs = norms.get(v.metric_id)
        if not refs:
            continue
        c = compare(v, aggregate(refs), (within_sd or {}).get(v.metric_id))
        if c is not None:
            out.append(c)
    return out
