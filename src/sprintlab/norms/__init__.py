"""Literature norms: elite reference values with full provenance (``norms/*.yaml``)."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

StartType = Literal["blocks", "three_point"]
#: Start performed by a reference population: ours, or a crouch start without blocks (feet on the
#: floor, hands not described), the closest published proxy of a three-point start.
NormStartType = Literal["blocks", "three_point", "crouch_no_blocks"]
NORMS_DIR = Path(__file__).resolve().parents[3] / "norms"


class Population(BaseModel):
    model_config = ConfigDict(extra="forbid")

    level: str
    sex: Literal["M", "F", "mixed"]
    n: int = Field(ge=1)
    cohort: str = Field(description="identifies the athletes, to detect overlapping samples")


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid")

    citation: str
    doi: str
    location: str = Field(description="exact table / figure / page where the value is printed")
    accessed_via: str = Field(description="how the value was read (open-access PDF, HTML...)")


class Norm(BaseModel):
    """One elite reference value. Never entered without reading it in the source."""

    model_config = ConfigDict(extra="forbid")

    norm_id: str
    metric_id: str
    mean: float
    sd: float = Field(gt=0)
    unit: Literal["deg", "s", "m", "m/s", "ratio", "dimensionless"]
    population: Population
    start_type: NormStartType = Field(description="start the reference athletes performed")
    method: str
    source: Source
    definition_match: str = Field(description="how the authors' definition maps to the metric")
    better: Literal["higher", "lower", "target"] = Field(
        description="direction associated with performance, 'target' if none is established"
    )
    evidence_level: Literal["A", "B", "C"]
    importance: float = Field(ge=0, le=1)
    importance_rationale: str
    reliability: Literal["high", "medium", "low"]
    notes: str = ""

    def z(self, value: float) -> float:
        """Signed deviation from the elite mean in elite standard deviations."""
        return (value - self.mean) / self.sd

    def assess(self, value: float) -> tuple[float, str]:
        """Performance-oriented deviation and its reading.

        For ``better`` = higher/lower the score is positive when the value is on the better side
        ("better") and negative otherwise ("worse"); for ``target`` it is ``|z|`` ("off target"
        beyond 1 SD, "within" otherwise).
        """
        z = self.z(value)
        if self.better == "target":
            return abs(z), "within" if abs(z) <= 1 else "off target"
        oriented = z if self.better == "higher" else -z
        return oriented, "better" if oriented >= 0 else "worse"

    @model_validator(mode="after")
    def _direction_needs_evidence(self) -> Norm:
        if self.better != "target" and self.importance < 0.4:
            raise ValueError(
                f"{self.norm_id}: a performance direction needs a justified importance"
            )
        return self


class NormFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    norms: list[Norm]


def load_norms(directory: Path = NORMS_DIR) -> dict[str, list[Norm]]:
    """All norms grouped by metric id. Norm ids must be unique across files."""
    by_metric: dict[str, list[Norm]] = {}
    seen: set[str] = set()
    for path in sorted(directory.glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        # Top-level keys starting with "_" only hold YAML anchors shared by the entries.
        data = {k: v for k, v in data.items() if not k.startswith("_")}
        for norm in NormFile.model_validate(data).norms:
            if norm.norm_id in seen:
                raise ValueError(f"duplicate norm_id {norm.norm_id} in {path.name}")
            seen.add(norm.norm_id)
            by_metric.setdefault(norm.metric_id, []).append(norm)
    return by_metric
