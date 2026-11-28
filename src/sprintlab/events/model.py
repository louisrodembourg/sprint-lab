"""Event and phase data model (serialised to ``<clip>.events.json``)."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

EventName = Literal[
    "start_signal",
    "set_start",
    "first_movement",
    "rear_foot_off",
    "front_foot_off",
    "touchdown",
    "toe_off",
]


class Event(BaseModel):
    """One instant. ``t`` is in clip time (seconds from the first frame), sub-frame resolution."""

    model_config = ConfigDict(frozen=True)

    name: EventName
    t: float
    frame: int = Field(description="nearest decoded frame index")
    uncertainty_s: float = Field(ge=0, description="± time uncertainty of the detection")
    side: Literal["left", "right"] | None = None
    step: int | None = Field(default=None, ge=1, description="step number for contact events")


class Contact(BaseModel):
    model_config = ConfigDict(frozen=True)

    step: int = Field(ge=1)
    side: Literal["left", "right"]
    touchdown: Event
    toe_off: Event

    @property
    def contact_time(self) -> float:
        return self.toe_off.t - self.touchdown.t


class StartEvents(BaseModel):
    """All events of one block start, plus how they were obtained."""

    video: str | None = None
    fps: float
    direction: int = Field(description="+1 running towards image right, -1 towards image left")
    front_leg: Literal["left", "right"]
    body_height_px: float
    body_height_method: str = "segment chain"
    set_window: tuple[float, float] = Field(description="(start, end) of the set position, s")
    events: list[Event]
    contacts: list[Contact]
    warnings: list[str] = Field(default_factory=list)

    def phase_at(self, t: float) -> str:
        """Human-readable phase at clip time ``t`` (used on overlays)."""
        set_start = self.set_window[0]
        first = self.get("first_movement")
        exit_ = self.get("front_foot_off")
        if t < set_start:
            return ""
        if first is None or t < first.t:
            return "set"
        if exit_ is None or t < exit_.t:
            return "block push"
        for c in self.contacts:
            if t < c.touchdown.t:
                return f"flight -> step {c.step}"
            if t <= c.toe_off.t:
                return f"step {c.step} contact ({c.side})"
        return "flight" if self.contacts else ""

    def get(self, name: EventName) -> Event | None:
        return next((e for e in self.events if e.name == name), None)

    def save(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.model_dump_json(indent=2))
        return path

    @classmethod
    def load(cls, path: Path) -> StartEvents:
        return cls.model_validate_json(path.read_text())
