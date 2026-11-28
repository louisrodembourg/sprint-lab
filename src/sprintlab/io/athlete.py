"""Athlete profile (anthropometrics and performance), stored locally in ``data/athlete.yaml``.

The file is gitignored because it holds personal data;
``examples/athlete.example.yaml`` documents the format.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

Metres = Annotated[float, Field(gt=0, lt=3)]
Seconds = Annotated[float, Field(gt=0)]


class SegmentLengths(BaseModel):
    """Segment lengths measured with a tape (metres), between the landmarks in the field docs."""

    model_config = ConfigDict(extra="forbid")

    thigh: Metres | None = Field(
        default=None, description="greater trochanter to lateral knee joint line"
    )
    shank: Metres | None = Field(
        default=None, description="lateral knee joint line to lateral malleolus"
    )
    foot: Metres | None = Field(default=None, description="heel to tip of the longest toe")
    trunk: Metres | None = Field(default=None, description="greater trochanter to acromion")
    leg: Metres | None = Field(
        default=None, description="greater trochanter to floor, standing barefoot"
    )


class Performance(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pb_100m: Seconds | None = None
    best_30m: Seconds | None = None
    best_30m_start: Literal["blocks", "standing", "flying"] | None = None


class AthleteProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    sex: Literal["M", "F"]
    height: Metres
    mass_kg: Annotated[float, Field(gt=20, lt=250)]
    segments: SegmentLengths = Field(default_factory=SegmentLengths)
    performance: Performance = Field(default_factory=Performance)


def load_athlete(path: Path) -> AthleteProfile:
    with path.open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return AthleteProfile.model_validate(data)
