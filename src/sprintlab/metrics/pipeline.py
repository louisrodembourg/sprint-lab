"""Compute every metric of a clip from its raw keypoints and detected events."""

from __future__ import annotations

import numpy as np

from sprintlab.events.model import StartEvents
from sprintlab.io.keypoints import PoseSequence
from sprintlab.metrics import start  # noqa: F401  (registers the metrics)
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


def compute_metrics(raw: PoseSequence, events: StartEvents) -> tuple[list[MetricValue], float]:
    """All registered metrics for ``raw`` keypoints and ``events``; returns (values, noise_px)."""
    filtered, _ = clean_pose(raw)
    unfiltered, _ = clean_pose(raw, lowpass=False)
    noise = keypoint_noise(filtered, unfiltered, events)
    return compute_all(MetricContext(seq=filtered, events=events, noise_px=noise)), noise
