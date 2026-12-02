"""Metric registry, values and the shared computation context.

Every metric is a pure function of a ``MetricContext`` registered with ``@metric``. Its spec holds
everything the documentation, the comparison and the UI need (definition, formula, unit, phase,
keypoints, sensitivity), so docs/metrics is generated from the code, never written by hand.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

import numpy as np
import numpy.typing as npt
from pydantic import BaseModel, ConfigDict

from sprintlab.events.model import StartEvents
from sprintlab.geometry.calibration import Scale
from sprintlab.io.keypoints import PoseSequence

FloatArray = npt.NDArray[np.float64]
Phase = Literal["set", "block", "step_1", "step_2", "step_3", "step_4"]
Unit = Literal["deg", "s", "m", "m/s", "ratio"]


class MetricValue(BaseModel):
    """One measured value with its uncertainty and a 0-1 confidence in the measurement."""

    model_config = ConfigDict(frozen=True)

    metric_id: str
    value: float | None
    unit: Unit
    uncertainty: float | None = None
    confidence: float = 0.0
    side: Literal["left", "right"] | None = None
    note: str = ""


@dataclass(frozen=True, slots=True)
class MetricSpec:
    metric_id: str
    name_en: str
    name_fr: str
    phase: Phase
    unit: Unit
    definition: str
    formula: str
    keypoints: tuple[str, ...]
    sensitivity: str
    fn: Callable[[MetricContext], MetricValue]
    #: needs a pixel → metre scale (calibration): not counted as missing when there is none
    needs_scale: bool = False


@dataclass(frozen=True, slots=True)
class MetricContext:
    """Inputs shared by all metrics of one clip.

    ``seq`` is the cleaned (low-passed) sequence, ``events`` the detected events, ``direction`` the
    running direction, ``noise_px`` the keypoint position noise estimated on the clip (used to
    propagate uncertainty to angles).
    """

    seq: PoseSequence
    events: StartEvents
    noise_px: float
    #: pixel → metre scale on the athlete's plane (ADR 0015), None when not calibrated
    scale: Scale | None = None
    #: whole-body centre of mass per frame, image pixels (de Leva 1996), None when not computed
    com: FloatArray | None = None
    #: thigh + shank length in pixels (set position), the normaliser of distance ratios
    leg_px: float | None = None


REGISTRY: dict[str, MetricSpec] = {}


def metric(
    metric_id: str,
    *,
    name_en: str,
    name_fr: str,
    phase: Phase,
    unit: Unit,
    definition: str,
    formula: str,
    keypoints: tuple[str, ...],
    sensitivity: str,
    needs_scale: bool = False,
) -> Callable[[Callable[[MetricContext], MetricValue]], Callable[[MetricContext], MetricValue]]:
    """Register a metric function under ``metric_id`` (ids are unique)."""

    def register(
        fn: Callable[[MetricContext], MetricValue],
    ) -> Callable[[MetricContext], MetricValue]:
        if metric_id in REGISTRY:
            raise ValueError(f"metric {metric_id} registered twice")
        REGISTRY[metric_id] = MetricSpec(
            metric_id,
            name_en,
            name_fr,
            phase,
            unit,
            definition,
            formula,
            keypoints,
            sensitivity,
            fn,
            needs_scale,
        )
        return fn

    return register


def compute_all(ctx: MetricContext) -> list[MetricValue]:
    """Every registered metric; a metric that cannot be computed returns ``value=None`` + note."""
    out = []
    for spec in REGISTRY.values():
        try:
            out.append(spec.fn(ctx))
        except (ValueError, KeyError, IndexError) as exc:
            out.append(
                MetricValue(metric_id=spec.metric_id, value=None, unit=spec.unit, note=str(exc))
            )
    return out
