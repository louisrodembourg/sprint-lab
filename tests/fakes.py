"""Deterministic test doubles for pose models and pose sequences."""

from __future__ import annotations

import numpy as np

from sprintlab.io.keypoints import PoseSequence
from sprintlab.pose.base import Detection, UInt8Array
from sprintlab.pose.skeleton import HALPE26


def stick_figure(cx: float, top: float, height: float, phase: float = 0.0) -> np.ndarray:
    """(26, 2) plausible side-view keypoints; ``phase`` swings the limbs."""
    k = np.zeros((len(HALPE26), 2))
    k[:, 0] = cx + 0.1 * height * np.sin(phase + np.arange(len(HALPE26)))
    k[:, 1] = top + height * np.linspace(0.05, 0.95, len(HALPE26))
    return k


def detection(
    cx: float, top: float, height: float, phase: float = 0.0, conf: float = 0.9
) -> Detection:
    width = 0.4 * height
    return Detection(
        bbox=np.array([cx - width / 2, top, cx + width / 2, top + height]),
        keypoints=stick_figure(cx, top, height, phase),
        scores=np.full(len(HALPE26), conf),
    )


class FakePoseModel:
    """Returns one moving athlete per image and records the image shapes it received."""

    def __init__(self) -> None:
        self.shapes: list[tuple[int, ...]] = []

    @property
    def name(self) -> str:
        return "fake"

    @property
    def keypoint_names(self) -> tuple[str, ...]:
        return HALPE26

    @property
    def provenance(self) -> dict[str, str]:
        return {"model": "fake", "pose_weights_sha256": "0" * 64}

    def __call__(self, image_bgr: UInt8Array) -> list[Detection]:
        i = len(self.shapes)
        self.shapes.append(image_bgr.shape)
        h, w = image_bgr.shape[:2]
        return [detection(cx=w * 0.3 + 2 * i, top=h * 0.1, height=h * 0.7, phase=0.3 * i)]


def pose_sequence(
    n: int = 10, missing: tuple[int, ...] = (3,), t: np.ndarray | None = None
) -> PoseSequence:
    k = len(HALPE26)
    xy = np.stack([stick_figure(100 + i, 20, 120, 0.3 * i) for i in range(n)])
    conf = np.full((n, k), 0.9)
    bbox = np.tile([70.0, 20.0, 130.0, 140.0], (n, 1))
    for i in missing:
        xy[i], conf[i], bbox[i] = np.nan, 0.0, np.nan
    return PoseSequence(
        frame=np.arange(n, dtype=np.int64),
        t=np.arange(n) / 60.0 if t is None else np.asarray(t, dtype=np.float64),
        xy=xy,
        conf=conf,
        bbox=bbox,
        keypoint_names=HALPE26,
        meta={"model": "fake"},
    )
