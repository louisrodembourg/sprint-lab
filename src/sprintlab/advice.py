"""Ranked coaching advice from the comparisons with the elite references (ADR 0007, ADR 0019).

``priority = min(|z|, 3) * importance * confidence * transfer`` where

- ``|z|`` is the deviation from the elite mean in elite SDs, capped at 3 so one wild value (often a
  measurement problem) cannot outrank everything else;
- ``importance`` (0-1) comes from the norm file, with its rationale and evidence level;
- ``confidence`` (0-1) is the metric's measurement confidence times a weight for the norm's
  reliability (``RELIABILITY_WEIGHT``);
- ``transfer`` is 1 for a reference of the clip's own start type and ``TRANSFER_WEIGHT`` for a
  reference borrowed from another start (e.g. blocks for a three-point start): part of such a gap is
  the start type itself. It lowers the rank only, never the confidence or the significance.

Advice is only produced for **significant** deviations on the unfavourable side (see
``sprintlab.compare``) with a confidence of at least ``MIN_CONFIDENCE``. Cues and drills come from
``cues/*.yaml`` (evidence level C: coaching heuristics, not study findings).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict

from sprintlab.compare import Comparison
from sprintlab.norms import StartType

CUES_DIR = Path(__file__).resolve().parents[2] / "cues"
Z_CAP = 3.0
MIN_CONFIDENCE = 0.3
RELIABILITY_WEIGHT = {"high": 1.0, "medium": 0.85, "low": 0.5}
#: Priority weight of a reference from another start type (judgement-based, ADR 0019).
TRANSFER_WEIGHT = 0.5
Direction = Literal["above", "below"]


class Cue(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    cue_en: str
    cue_fr: str
    drill_en: str
    drill_fr: str


class CueSet(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    below: Cue
    above: Cue


class CueFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str
    source_fr: str
    evidence_level: Literal["A", "B", "C"]
    cues: dict[str, CueSet]


class CueLibrary(BaseModel):
    model_config = ConfigDict(frozen=True)

    by_metric: dict[str, CueSet]
    source: dict[str, str]
    source_fr: dict[str, str]
    evidence_level: dict[str, str]


def load_cues(directory: Path = CUES_DIR) -> CueLibrary:
    """All cues by metric id; a metric may appear in only one file."""
    by_metric: dict[str, CueSet] = {}
    source: dict[str, str] = {}
    source_fr: dict[str, str] = {}
    evidence: dict[str, str] = {}
    for path in sorted(directory.glob("*.yaml")):
        data = CueFile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
        for metric_id, cue_set in data.cues.items():
            if metric_id in by_metric:
                raise ValueError(f"cues for {metric_id} defined twice ({path.name})")
            by_metric[metric_id] = cue_set
            source[metric_id] = data.source
            source_fr[metric_id] = data.source_fr
            evidence[metric_id] = data.evidence_level
    return CueLibrary(
        by_metric=by_metric, source=source, source_fr=source_fr, evidence_level=evidence
    )


class Advice(BaseModel):
    """One ranked correction cue with the full calculation behind its rank."""

    model_config = ConfigDict(frozen=True)

    rank: int
    metric_id: str
    value: float
    uncertainty: float | None
    unit: str
    side: str | None
    elite_mean: float
    elite_sd: float
    elite_n: int
    direction: Direction
    z: float
    z_capped: float
    importance: float
    measurement_confidence: float
    reliability: str
    confidence: float
    transfer_weight: float = 1.0
    priority: float
    why: str
    sources: tuple[str, ...]
    reference_start_types: tuple[str, ...] = ("blocks",)
    cue: Cue
    cue_source: str
    cue_source_fr: str
    cue_evidence_level: str


def confidence_of(comparison: Comparison) -> float:
    """Measurement confidence weighted by the reliability of the elite reference."""
    weight = RELIABILITY_WEIGHT[comparison.reference.reliability]
    return comparison.metric.confidence * weight


def transfer_weight(comparison: Comparison, start_type: StartType) -> float:
    """1 for a reference of the clip's start type, ``TRANSFER_WEIGHT`` for a borrowed one."""
    return 1.0 if start_type in comparison.reference.start_types else TRANSFER_WEIGHT


def rank_advice(
    comparisons: Sequence[Comparison], cues: CueLibrary, start_type: StartType
) -> list[Advice]:
    """Advice for significant unfavourable deviations, highest priority first."""
    drafts = []
    for c in comparisons:
        conf = confidence_of(c)
        cue_set = cues.by_metric.get(c.metric.metric_id)
        if not c.significant or conf < MIN_CONFIDENCE or cue_set is None:
            continue
        assert c.metric.value is not None  # comparisons exist only for measured values
        z_capped = min(abs(c.z), Z_CAP)
        ref = c.reference
        transfer = transfer_weight(c, start_type)
        drafts.append(
            Advice(
                rank=0,
                metric_id=c.metric.metric_id,
                value=c.metric.value,
                uncertainty=c.metric.uncertainty,
                unit=c.metric.unit,
                side=c.metric.side,
                elite_mean=ref.mean,
                elite_sd=ref.sd,
                elite_n=ref.n,
                direction=c.deviation,
                z=c.z,
                z_capped=z_capped,
                importance=ref.importance,
                measurement_confidence=c.metric.confidence,
                reliability=ref.reliability,
                confidence=conf,
                transfer_weight=transfer,
                priority=z_capped * ref.importance * conf * transfer,
                why=ref.importance_rationale,
                sources=ref.sources,
                reference_start_types=ref.start_types,
                cue=getattr(cue_set, c.deviation),
                cue_source=cues.source[c.metric.metric_id],
                cue_source_fr=cues.source_fr[c.metric.metric_id],
                cue_evidence_level=cues.evidence_level[c.metric.metric_id],
            )
        )
    drafts.sort(key=lambda a: (-a.priority, a.metric_id))
    return [a.model_copy(update={"rank": i + 1}) for i, a in enumerate(drafts)]


def missing_cues(metric_ids: Mapping[str, object], cues: CueLibrary) -> list[str]:
    """Metric ids (e.g. those with a norm) that have no cue set."""
    return sorted(m for m in metric_ids if m not in cues.by_metric)
