"""A pose "model" that replays the synthetic block start, for demos and end-to-end tests.

It ignores the images: call ``i`` returns frame ``i`` of ``synthetic_start(realistic=True)``
(60 fps), the start the event and metric benchmarks are built on. A **60 fps** video of at least
126 frames gets a complete, known analysis without model weights; at another frame rate the
replayed start is stretched or squashed in time. Reports say it is synthetic (``synthetic_pose``).
Never use it on real footage.
"""

from __future__ import annotations

import numpy as np

from sprintlab.events.synthetic import synthetic_start
from sprintlab.pose.base import Detection, UInt8Array
from sprintlab.pose.skeleton import HALPE26


class SyntheticPoseModel:
    """One per video: it counts the frames it has been given."""

    def __init__(self) -> None:
        self._seq = synthetic_start(realistic=True)
        self._calls = 0

    @property
    def name(self) -> str:
        return "synthetic"

    @property
    def keypoint_names(self) -> tuple[str, ...]:
        return HALPE26

    @property
    def provenance(self) -> dict[str, str]:
        return {"model": "synthetic (replayed block start, not a real detection)"}

    @property
    def n_frames(self) -> int:
        return len(self._seq)

    def __call__(self, image_bgr: UInt8Array) -> list[Detection]:
        i = self._calls
        self._calls += 1
        if i >= len(self._seq) or np.isnan(self._seq.bbox[i, 0]):
            return []
        return [
            Detection(
                bbox=self._seq.bbox[i].copy(),
                keypoints=self._seq.xy[i].copy(),
                scores=self._seq.conf[i].copy(),
            )
        ]
