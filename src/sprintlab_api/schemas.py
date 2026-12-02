"""Request and response models of the API (the TypeScript client is generated from them)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from sprintlab.compare import Reference
from sprintlab.geometry.calibration import Scale
from sprintlab.metrics.core import Phase, Unit
from sprintlab_api.db import Clip, TrainingSession

StartTypeIn = Literal["blocks", "three_point"]


class SessionCreate(BaseModel):
    day: date
    place: str = Field(default="", max_length=200)
    notes: str = Field(default="", max_length=5000)


class ClipRead(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: int
    session_id: int
    filename: str
    start_type: StartTypeIn
    status: Literal["uploading", "queued", "running", "done", "failed"]
    step: str
    verdict: Literal["ok", "inconclusive"] | None
    error: str | None
    created_at: datetime
    finished_at: datetime | None

    @classmethod
    def of(cls, clip: Clip) -> ClipRead:
        return cls.model_validate(clip, from_attributes=True)


class CalibrationResult(BaseModel):
    """The scale the cones give and the clips queued again to use it."""

    scale: Scale
    reanalysed: list[int]


class SessionRead(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: int
    day: date
    place: str
    notes: str
    created_at: datetime
    clips: list[ClipRead]

    @classmethod
    def of(cls, session: TrainingSession, clips: list[Clip]) -> SessionRead:
        return cls(
            id=session.id or 0,
            day=session.day,
            place=session.place,
            notes=session.notes,
            created_at=session.created_at,
            clips=[ClipRead.of(c) for c in clips],
        )


class PoseTrack(BaseModel):
    """The athlete's filtered keypoints for the web overlay, in upright source pixels.

    The player scales them by ``video.videoWidth / width`` (the proxy may be downscaled) and picks
    the frame whose ``t`` is nearest to the video's current time.
    """

    width: int
    height: int
    names: list[str]
    links: list[tuple[str, str]]
    sides: dict[str, Literal["left", "right", "center"]]
    frame: list[int]
    t: list[float]
    #: per frame, per keypoint: ``[x, y]`` or ``None`` (not detected or low confidence)
    xy: list[list[tuple[float, float] | None]]


class CatalogEntry(BaseModel):
    """A metric's definition and its elite reference for one start type (``None``: no norm)."""

    metric_id: str
    name_en: str
    name_fr: str
    phase: Phase
    unit: Unit
    definition: str
    reference: Reference | None
    #: the reference comes from another start type (a flagged proxy for a three-point start)
    transferred: bool
    #: no published reference: the reference is the aggregated elite video library
    from_video: bool = False
