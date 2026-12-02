"""Analysis report data model (``report.json``): everything the HTML report and the UI display."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from sprintlab.advice import Advice
from sprintlab.compare import Comparison
from sprintlab.events.model import StartEvents
from sprintlab.geometry.calibration import Scale
from sprintlab.metrics.core import MetricValue
from sprintlab.norms import StartType
from sprintlab.quality.camera_motion import CameraMotion
from sprintlab.quality.video_qc import QCReport

SCHEMA_VERSION = 1


class Curve(BaseModel):
    """One angle time series in the sagittal frame (``None`` where keypoints are missing)."""

    model_config = ConfigDict(frozen=True)

    curve_id: str
    name_en: str
    name_fr: str
    unit: Literal["deg"] = "deg"
    t: list[float]
    values: list[float | None]


class Reason(BaseModel):
    """Why a result is inconclusive, or a caveat. ``detail`` comes from lower modules (English)."""

    model_config = ConfigDict(frozen=True)

    code: str
    en: str
    fr: str
    detail: str = ""


class Report(BaseModel):
    schema_version: int = SCHEMA_VERSION
    generated_at: str
    sprintlab_version: str
    video: str
    verdict: Literal["ok", "inconclusive"]
    start_type: StartType = "blocks"
    time_scale: float = Field(
        default=1.0,
        gt=0,
        description="real seconds per video second (< 1 for slow motion: playback / capture fps)",
    )
    reasons: list[Reason] = Field(
        default_factory=list, description="why the result is inconclusive, or caveats if ok"
    )
    qc: QCReport | None = None
    camera: CameraMotion | None = Field(
        default=None, description="background drift (fixed camera?)"
    )
    pose: dict[str, Any] = Field(default_factory=dict, description="pose model provenance")
    events: StartEvents | None = None
    noise_px: float | None = None
    scale: Scale | None = Field(default=None, description="pixel → metre scale (ADR 0015)")
    metrics: list[MetricValue] = Field(default_factory=list)
    comparisons: list[Comparison] = Field(default_factory=list)
    advice: list[Advice] = Field(default_factory=list)
    curves: list[Curve] = Field(default_factory=list)
    files: dict[str, str] = Field(default_factory=dict, description="output files, relative names")

    def save(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.model_dump_json(indent=2) + "\n", encoding="utf-8")
        return path

    @classmethod
    def load(cls, path: Path) -> Report:
        return cls.model_validate_json(path.read_text(encoding="utf-8"))
