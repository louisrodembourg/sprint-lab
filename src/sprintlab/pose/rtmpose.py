"""RTMPose (Halpe26, body + feet) adapter through rtmlib: YOLOX person detector + RTMPose."""

from __future__ import annotations

from importlib.metadata import version
from typing import Any, Literal

import numpy as np

from sprintlab.pose.base import Detection, UInt8Array
from sprintlab.pose.skeleton import HALPE26
from sprintlab.pose.weights import HF_COMMIT, WEIGHTS, ensure_weights

Size = Literal["m", "x"]

#: (pose weights, pose input (w, h), detector weights, detector input (h, w))
_CONFIGS: dict[str, tuple[str, tuple[int, int], str, tuple[int, int]]] = {
    "m": ("rtmpose-m-halpe26", (192, 256), "yolox-m-humanart", (640, 640)),
    "x": ("rtmpose-x-halpe26", (288, 384), "yolox-x-humanart", (640, 640)),
}


class RTMPoseHalpe26:
    """Top-down pose estimation: every detected person gets 26 keypoints (incl. heels and toes).

    Runs on CPU (onnxruntime). The CoreML provider was evaluated on an M3 Pro and rejected: the
    detector fails to load and RTMPose returns keypoints off by hundreds of pixels (2026-11-28).
    """

    def __init__(self, size: Size = "m", det_score_thr: float = 0.5):
        from rtmlib import YOLOX, RTMPose  # heavy import, deferred

        pose_name, pose_input, det_name, det_input = _CONFIGS[size]
        self._size = size
        self._pose_weights = WEIGHTS[pose_name]
        self._det_weights = WEIGHTS[det_name]
        self._detector: Any = YOLOX(
            str(ensure_weights(self._det_weights)),
            model_input_size=det_input,
            score_thr=det_score_thr,
            backend="onnxruntime",
            device="cpu",
        )
        self._pose: Any = RTMPose(
            str(ensure_weights(self._pose_weights)),
            model_input_size=pose_input,
            backend="onnxruntime",
            device="cpu",
        )

    @property
    def name(self) -> str:
        return f"rtmpose-{self._size}-halpe26"

    @property
    def keypoint_names(self) -> tuple[str, ...]:
        return HALPE26

    @property
    def provenance(self) -> dict[str, str]:
        return {
            "model": self.name,
            "pose_weights_sha256": self._pose_weights.sha256,
            "detector": self._det_weights.name,
            "detector_weights_sha256": self._det_weights.sha256,
            "weights_source": f"huggingface:{self._pose_weights.url.split('/resolve/')[0]}"
            f"@{HF_COMMIT}",
            "rtmlib": version("rtmlib"),
            "onnxruntime": version("onnxruntime"),
            "device": "cpu",
        }

    def __call__(self, image_bgr: UInt8Array) -> list[Detection]:
        bboxes = np.asarray(self._detector(image_bgr), dtype=np.float64).reshape(-1, 4)
        if bboxes.shape[0] == 0:
            return []
        keypoints, scores = self._pose(image_bgr, bboxes=bboxes)
        keypoints = np.asarray(keypoints, dtype=np.float64)
        scores = np.asarray(scores, dtype=np.float64)
        return [
            Detection(bbox=bboxes[i], keypoints=keypoints[i], scores=scores[i])
            for i in range(bboxes.shape[0])
        ]
