"""Model-agnostic pose interface. Every adapter (RTMPose, MediaPipe, YOLO...) implements it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import numpy as np
import numpy.typing as npt

FloatArray = npt.NDArray[np.float64]
UInt8Array = npt.NDArray[np.uint8]


@dataclass(frozen=True, slots=True)
class Detection:
    """One person in one image.

    ``bbox`` is ``(x0, y0, x1, y1)`` in pixels; ``keypoints`` is ``(K, 2)`` pixel coordinates in
    the upright image (origin top-left, y down); ``scores`` is ``(K,)`` model confidences.
    """

    bbox: FloatArray
    keypoints: FloatArray
    scores: FloatArray

    @property
    def height(self) -> float:
        return float(self.bbox[3] - self.bbox[1])

    @property
    def center(self) -> FloatArray:
        c: FloatArray = np.array(
            [(self.bbox[0] + self.bbox[2]) / 2, (self.bbox[1] + self.bbox[3]) / 2]
        )
        return c


class PoseModel(Protocol):
    """Detect people and estimate their keypoints in a BGR image."""

    @property
    def name(self) -> str: ...

    @property
    def keypoint_names(self) -> tuple[str, ...]: ...

    @property
    def provenance(self) -> dict[str, str]:
        """Model/weights identification recorded with every output (versions, hashes)."""
        ...

    def __call__(self, image_bgr: UInt8Array) -> list[Detection]: ...
