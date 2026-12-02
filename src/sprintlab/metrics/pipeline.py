"""Compute every metric of a clip from its raw keypoints and detected events."""

from __future__ import annotations

import numpy as np

from sprintlab.events.model import StartEvents
from sprintlab.geometry.calibration import (
    CalibrationInput,
    Scale,
    from_anthropometry,
    from_cones,
    leg_length_px,
)
from sprintlab.geometry.com import Sex, body_com
from sprintlab.io.athlete import AthleteProfile
from sprintlab.io.keypoints import PoseSequence
from sprintlab.metrics import spatial, start  # noqa: F401  (registers the metrics)
from sprintlab.metrics.core import MetricContext, MetricValue, compute_all
from sprintlab.signal.clean import clean_pose


def keypoint_noise(filtered: PoseSequence, unfiltered: PoseSequence, events: StartEvents) -> float:
    """Keypoint position noise (px): sd of unfiltered - filtered positions in the set position.

    The athlete is still there, so the difference is measurement noise, not motion.
    """
    first = events.get("first_movement")
    end = first.t if first is not None else events.set_window[1]
    rows = (filtered.t >= events.set_window[0]) & (filtered.t < end)
    diff = (unfiltered.xy[rows] - filtered.xy[rows]).reshape(-1)
    diff = diff[np.isfinite(diff)]
    return float(np.std(diff)) if diff.size > 10 else 2.0


def set_window(events: StartEvents) -> tuple[float, float]:
    """From the start of the set position to the first movement (the athlete is still)."""
    first = events.get("first_movement")
    return events.set_window[0], first.t if first is not None else events.set_window[1]


def clip_scale(
    seq: PoseSequence,
    events: StartEvents,
    calibration: CalibrationInput | None,
    athlete: AthleteProfile | None,
) -> Scale | None:
    """Cones when given, else the athlete's taped thigh + shank, else None (ADR 0015)."""
    if calibration is not None:
        return from_cones(calibration)
    seg = athlete.segments if athlete is not None else None
    if seg is not None and seg.thigh and seg.shank:
        try:
            return from_anthropometry(
                seq,
                seg.thigh,
                seg.shank,
                set_window(events),
                athlete.sex,  # type: ignore[union-attr]
            )
        except ValueError:
            return None
    return None


def compute_metrics(
    raw: PoseSequence,
    events: StartEvents,
    *,
    calibration: CalibrationInput | None = None,
    athlete: AthleteProfile | None = None,
) -> tuple[list[MetricValue], float, Scale | None]:
    """All registered metrics for ``raw`` keypoints and ``events``.

    Returns (values, noise_px, scale). ``calibration`` (clicked cones) or the athlete profile
    (taped thigh + shank) give the metre scale; without either, distances are ratios only.
    """
    filtered, _ = clean_pose(raw)
    unfiltered, _ = clean_pose(raw, lowpass=False)
    noise = keypoint_noise(filtered, unfiltered, events)
    sex: Sex = athlete.sex if athlete is not None else "M"
    scale = clip_scale(filtered, events, calibration, athlete)
    com, _ = body_com(filtered.xy.astype(np.float64), sex)
    try:
        leg_px: float | None = leg_length_px(filtered, set_window(events), sex)[0]
    except ValueError:
        leg_px = None
    ctx = MetricContext(
        seq=filtered, events=events, noise_px=noise, scale=scale, com=com, leg_px=leg_px
    )
    return compute_all(ctx), noise, scale
