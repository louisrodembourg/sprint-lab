"""Register every frame's background to a reference frame and stabilise the keypoints (ADR 0017).

A tripod that drifts, tilts or is touched moves the whole image: every keypoint then moves although
the athlete does not, and a still set position can look like a start. Each frame where the athlete
is detected is registered **directly** to a reference frame (the first one with the athlete, the
closest to the tripod set-up): ORB features on the background (athlete box masked, as in
``camera_motion``), cross-checked matches, and a RANSAC similarity (shift, rotation, scale). Direct
registration does not accumulate frame-to-frame errors (on a real 20 s clip the accumulated KLT
drift read 168 px where the camera moved at most ~80 px). The keypoints are then mapped into the
reference frame; the overlay maps them back.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import numpy.typing as npt

from sprintlab.io.keypoints import PoseSequence
from sprintlab.io.video import iter_bgr_frames
from sprintlab.quality.masks import athlete_mask

FloatArray = npt.NDArray[np.float64]

#: Frames are downscaled to this width: twice the 480 px of the drift check, which left a 6.4 px
#: median residual on 4K footage (one work pixel = 8 px).
WORK_WIDTH = 960
#: ORB features per frame (background only).
N_FEATURES = 2000
#: RANSAC inlier distance, in work pixels.
RANSAC_PX = 2.0
#: Fewer inliers than this: the frame is not registered.
MIN_INLIERS = 30


@dataclass(frozen=True)
class CameraPath:
    """Per decoded frame: the similarity mapping reference-frame pixels to that frame's pixels.

    ``matrix`` is ``(N, 2, 3)``, NaN where the frame was not registered (athlete absent, too few
    background matches); ``residual_px`` the median distance of the inliers to the fitted mapping,
    in full-resolution pixels. ``registered`` marks the frames to register (athlete detected).
    """

    matrix: FloatArray
    inliers: npt.NDArray[np.int64]
    residual_px: FloatArray
    registered: npt.NDArray[np.bool_]
    reference: int

    @property
    def ok(self) -> npt.NDArray[np.bool_]:
        mask: npt.NDArray[np.bool_] = ~np.isnan(self.matrix[:, 0, 0])
        return mask

    def shift_px(self, point: FloatArray) -> FloatArray:
        """Displacement (N, 2) of reference-frame ``point`` in each frame (NaN if unregistered)."""
        mapped = self.matrix[:, :, :2] @ point + self.matrix[:, :, 2]
        out: FloatArray = mapped - point
        return out

    def rotation_deg(self) -> FloatArray:
        rot: FloatArray = np.degrees(np.arctan2(self.matrix[:, 1, 0], self.matrix[:, 0, 0]))
        return rot

    def scale(self) -> FloatArray:
        s: FloatArray = np.hypot(self.matrix[:, 0, 0], self.matrix[:, 1, 0])
        return s


def _gray(bgr: npt.NDArray[np.uint8]) -> tuple[npt.NDArray[np.uint8], float]:
    scale = min(1.0, WORK_WIDTH / bgr.shape[1])
    small = cv2.resize(bgr, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    gray: npt.NDArray[np.uint8] = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype(np.uint8)
    return gray, scale


def register_background(video: Path, bbox: FloatArray) -> CameraPath:
    """Register the background of every frame where the athlete is detected to the first one.

    ``bbox`` is the athlete box per decoded frame (``(N, 4)`` x0, y0, x1, y1 in upright pixels,
    NaN when not detected), aligned with ``iter_bgr_frames``.
    """
    n = len(bbox)
    detected = ~np.isnan(bbox[:, 0])
    if detected.sum() < 2:
        raise ValueError("athlete detected on fewer than 2 frames")
    reference = int(np.flatnonzero(detected)[0])
    last = int(np.flatnonzero(detected)[-1])
    matrix = np.full((n, 2, 3), np.nan)
    inliers = np.zeros(n, dtype=np.int64)
    residual = np.full(n, np.nan)
    orb = cv2.ORB.create(nfeatures=N_FEATURES)
    matcher = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
    ref_kp: Sequence[cv2.KeyPoint] = ()
    ref_desc: npt.NDArray[Any] | None = None
    for i, _t, bgr in iter_bgr_frames(video):
        if i > last:
            break
        if i >= n or not detected[i]:
            continue
        gray, scale = _gray(bgr)
        kp, desc = orb.detectAndCompute(gray, athlete_mask(gray.shape, bbox[i], scale))
        if i == reference:
            ref_kp, ref_desc = kp, desc
            matrix[i] = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]
            inliers[i], residual[i] = len(kp), 0.0
            continue
        if ref_desc is None or desc is None or len(kp) < MIN_INLIERS:
            continue
        matches = matcher.match(ref_desc, desc)
        if len(matches) < MIN_INLIERS:
            continue
        a = np.array([ref_kp[m.queryIdx].pt for m in matches], dtype=np.float32) / scale
        b = np.array([kp[m.trainIdx].pt for m in matches], dtype=np.float32) / scale
        fit, keep = cv2.estimateAffinePartial2D(
            a, b, method=cv2.RANSAC, ransacReprojThreshold=RANSAC_PX / scale
        )
        if fit is None or keep is None or int(keep.sum()) < MIN_INLIERS:
            continue
        good = keep.ravel().astype(bool)
        pred = a[good] @ fit[:, :2].T + fit[:, 2]
        matrix[i] = fit
        inliers[i] = int(good.sum())
        residual[i] = float(np.median(np.linalg.norm(pred - b[good], axis=1)))
    return CameraPath(matrix, inliers, residual, detected, reference)


def _apply(points: FloatArray, m: FloatArray) -> FloatArray:
    out: FloatArray = points @ m[:, :2].T + m[:, 2]
    return out


def _boxes(bbox: FloatArray, m: FloatArray) -> FloatArray:
    x0, y0, x1, y1 = bbox
    corners = _apply(np.array([[x0, y0], [x1, y0], [x0, y1], [x1, y1]]), m)
    return np.concatenate([corners.min(axis=0), corners.max(axis=0)])


def _map(seq: PoseSequence, path: CameraPath, inverse: bool) -> PoseSequence:
    """Map each keypoint row through the camera mapping of its decoded frame (``seq.frame``)."""
    if len(seq) and int(seq.frame.max()) >= len(path.matrix):
        raise ValueError(
            f"camera path has {len(path.matrix)} frames, keypoints reach frame "
            f"{int(seq.frame.max())}"
        )
    ok = path.ok[seq.frame]
    xy = np.full_like(seq.xy, np.nan)
    bbox = np.full_like(seq.bbox, np.nan)
    for row in np.flatnonzero(ok):
        m = path.matrix[seq.frame[row]]
        m = cv2.invertAffineTransform(m) if inverse else m
        xy[row] = _apply(seq.xy[row], m)
        if not np.isnan(seq.bbox[row]).any():
            bbox[row] = _boxes(seq.bbox[row], m)
    conf = np.where(ok[:, None], seq.conf, 0.0)
    return replace(seq, xy=xy, bbox=bbox, conf=conf)


def stabilise(seq: PoseSequence, path: CameraPath) -> PoseSequence:
    """``seq`` in reference-frame pixels; frames that were not registered become undetected."""
    return _map(seq, path, inverse=True)


def unstabilise(seq: PoseSequence, path: CameraPath) -> PoseSequence:
    """Reference-frame keypoints back to each frame's own pixels (for the overlay)."""
    return _map(seq, path, inverse=False)
