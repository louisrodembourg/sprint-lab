"""Within-athlete variability over the starts of one session (ADR 0014).

For one athlete, the SEM is estimated directly as the SD of their repeated scores (Weir 2005,
J Strength Cond Res 19(1):231-240, p. 237: "the direct calculation of the SEM involves the
determination of the SD of a large number of scores from an individual"). The minimal difference
to be considered real is ``MD = SEM x 1.96 x sqrt(2)`` (Weir 2005, equation 13, p. 238).

Weir (pp. 236, 239) warns that a trend across trials (learning, fatigue) is systematic error, not
noise: each metric is tested for a linear trend over the order of the starts, with a liberal alpha
(0.10, as he suggests), and flagged when one is found.

With 3-8 starts the SD is itself a rough estimate; the summary says how many starts it rests on.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Sequence
from dataclasses import dataclass

from pydantic import BaseModel, Field
from scipy import stats

from sprintlab.advice import MIN_CONFIDENCE
from sprintlab.metrics.core import Unit
from sprintlab.norms import StartType
from sprintlab.report.model import Report

#: A metric needs this many starts for an SD (Weir: more is better; 3 is the bare minimum).
MIN_STARTS = 3
Z95 = 1.96
#: Liberal alpha for the trend test (Weir 2005, p. 239: "a more liberal alpha").
TREND_ALPHA = 0.10


@dataclass(frozen=True)
class Start:
    """One analysed start of the session, in the order it was run."""

    label: str
    report: Report


class MetricVariability(BaseModel):
    metric_id: str
    unit: Unit
    n: int = Field(description="starts where the metric was measured")
    mean: float
    sd: float = Field(description="SD of the athlete's starts = SEM (Weir 2005, p. 237)")
    cv: float | None = Field(description="SD / |mean|, None when the mean is ~0")
    minimal_difference: float = Field(description="SEM x 1.96 x sqrt(2) (Weir 2005, eq. 13)")
    trend_per_start: float = Field(description="slope of the value over the order of the starts")
    trend_p: float | None
    trend: bool = Field(description="a trend (fatigue / learning) at alpha 0.10: not just noise")
    values: list[float | None] = Field(description="one per start, in session order")


class StartTypeSummary(BaseModel):
    start_type: StartType
    starts: list[str] = Field(description="labels of the conclusive starts used")
    left_out: list[str] = Field(description="inconclusive starts, not used")
    metrics: list[MetricVariability]
    typical_start: str | None = Field(
        description="the start closest to the session (smallest mean |value - mean| / SD)"
    )
    note: str = ""


def _measured(report: Report) -> dict[str, tuple[float, Unit]]:
    return {
        m.metric_id: (m.value, m.unit)
        for m in report.metrics
        if m.value is not None and m.confidence >= MIN_CONFIDENCE
    }


def _trend(values: Sequence[tuple[int, float]]) -> tuple[float, float | None]:
    """Least-squares slope over the start order and its p-value (None when undefined)."""
    xs = [float(i) for i, _ in values]
    ys = [v for _, v in values]
    if len(set(xs)) < 3 or len(set(ys)) < 2:
        return 0.0, None
    fit = stats.linregress(xs, ys)
    p = float(fit.pvalue)
    return float(fit.slope), None if math.isnan(p) else p


def variability(values: Sequence[float | None], unit: Unit, metric_id: str) -> MetricVariability:
    """SD, CV, minimal difference and trend of one metric over the starts (``None`` = missing)."""
    present = [(i, v) for i, v in enumerate(values) if v is not None]
    if len(present) < MIN_STARTS:
        raise ValueError(f"{metric_id}: {len(present)} starts, need {MIN_STARTS}")
    xs = [v for _, v in present]
    mean = statistics.fmean(xs)
    sd = statistics.stdev(xs)
    slope, p = _trend(present)
    return MetricVariability(
        metric_id=metric_id,
        unit=unit,
        n=len(xs),
        mean=mean,
        sd=sd,
        cv=sd / abs(mean) if abs(mean) > 1e-9 else None,
        minimal_difference=sd * Z95 * math.sqrt(2),
        trend_per_start=slope,
        trend_p=p,
        trend=p is not None and p < TREND_ALPHA,
        values=list(values),
    )


def _typical(labels: Sequence[str], metrics: Sequence[MetricVariability]) -> str | None:
    scores: list[tuple[float, str]] = []
    for i, label in enumerate(labels):
        devs = [
            abs(v - m.mean) / m.sd for m in metrics if (v := m.values[i]) is not None and m.sd > 0
        ]
        if devs:
            scores.append((statistics.fmean(devs), label))
    return min(scores)[1] if scores else None


def summarise(starts: Sequence[Start]) -> list[StartTypeSummary]:
    """One summary per start type of the session (never mixing blocks and three-point)."""
    out = []
    for start_type in dict.fromkeys(s.report.start_type for s in starts):
        same = [s for s in starts if s.report.start_type == start_type]
        used = [s for s in same if s.report.verdict == "ok"]
        left_out = [s.label for s in same if s.report.verdict != "ok"]
        measured = [_measured(s.report) for s in used]
        units = {k: u for m in measured for k, (_, u) in m.items()}
        metrics = []
        for metric_id in sorted(units):
            values = [m[metric_id][0] if metric_id in m else None for m in measured]
            if sum(v is not None for v in values) >= MIN_STARTS:
                metrics.append(variability(values, units[metric_id], metric_id))
        labels = [s.label for s in used]
        notes = []
        if len(used) < MIN_STARTS:
            notes.append(f"{len(used)} conclusive starts: at least {MIN_STARTS} are needed")
        weak = sorted(
            {
                m.metric_id
                for s in used
                for m in s.report.metrics
                if m.value is not None and m.confidence < MIN_CONFIDENCE
            }
        )
        if weak:  # e.g. contact / flight times below 50 fps (ADR 0019): said, not silently dropped
            notes.append(f"low-confidence values left out: {', '.join(weak)}")
        note = "; ".join(notes)
        out.append(
            StartTypeSummary(
                start_type=start_type,
                starts=labels,
                left_out=left_out,
                metrics=metrics,
                typical_start=_typical(labels, metrics),
                note=note,
            )
        )
    return out


def within_sd(summary: StartTypeSummary) -> dict[str, float]:
    """The athlete's own SD per metric, for ``compare_all(within_sd=...)``."""
    return {m.metric_id: m.sd for m in summary.metrics}


def still_significant(report: Report, own_sd: dict[str, float]) -> list[str]:
    """Metrics of ``report`` still flagged once the athlete's own variability is counted."""
    from sprintlab.compare import compare_all
    from sprintlab.elite_profile import load_profile, references
    from sprintlab.norms import load_norms

    norms, _, _ = references(report.start_type, load_norms(), load_profile())
    return [
        c.metric.metric_id
        for c in compare_all(report.metrics, norms, within_sd=own_sd)
        if c.significant and c.metric.confidence >= MIN_CONFIDENCE  # as the advice does
    ]
