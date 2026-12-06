"""Detect a moving camera (tripod drift, tilt, hand-held, panning) from the video background.

Every event and distance assumes a **fixed camera**: if the phone moves, the whole body appears to
move in the image and a still set position looks like a start. A hand-held clip once produced
"set position held 0.03 s" for a set actually held 0.8 s (ADR 0008).

Method (ADR 0017, superseding the frame-to-frame KLT accumulation of ADR 0008): every frame where
the athlete is detected is registered to a reference frame (``stabilisation.register_background``).
The drift is the peak-to-peak displacement of the athlete's median position under those mappings,
in body heights. When the camera moved but the registration is reliable (most frames registered,
precise registration, no zoom), the keypoints are stabilised instead of rejecting the clip.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import numpy.typing as npt
from pydantic import BaseModel, ConfigDict, Field

from sprintlab.io.keypoints import PoseSequence
from sprintlab.quality.stabilisation import CameraPath, register_background, stabilise

FloatArray = npt.NDArray[np.float64]

#: Below this share of registered frames the camera stability is reported as unverified.
MIN_MEASURED_SHARE = 0.5
#: Background drift (peak-to-peak, in athlete body heights) above which the camera moved. A
#: tripod drifts < 0.005 h; the set-position noise band of event detection is 0.01 h.
MAX_DRIFT_H = 0.03
#: A tilt larger than this (degrees from the reference) counts as a moving camera even when the
#: athlete's box barely shifts (rotation about a point near the athlete): angles against the
#: horizontal (trunk, shank) would be off by the whole tilt, against ~0.5-1° uncertainties.
MAX_ROTATION_DEG = 0.5
#: A moving camera is corrected only if at least this share of the athlete's frames registered...
MIN_STABILISE_SHARE = 0.9
#: ... with a registration precision (95th percentile over frames) under this many body heights:
#: a third of the set-position noise band (0.01 h), so it cannot fake a start. The precision of a
#: frame is its inlier residual / sqrt(inliers): the residual of one point is mostly feature
#: localisation noise (~1 work pixel), which averages out over hundreds of points...
MAX_PRECISION_H = 0.0033
#: ... and a scale change under this (a zoom or a camera moving along its axis is not a tripod
#: wobble: the athlete and the background would not scale alike).
MAX_SCALE_CHANGE = 0.03


class CameraMotion(BaseModel):
    """How much the background moved while the athlete was visible, and whether it was corrected."""

    model_config = ConfigDict(frozen=True)

    frames: int
    measured_share: float = Field(description="share of the athlete's frames registered")
    drift_px: float
    drift_h: float
    t_start: float
    t_end: float
    rotation_deg: float = Field(default=0.0, description="largest rotation from the reference")
    scale_change: float = Field(default=0.0, description="largest |scale - 1| from the reference")
    residual_px: float = Field(
        default=0.0, description="inlier residual of one background point, p95 over frames"
    )
    precision_px: float = Field(
        default=0.0, description="registration precision (residual / sqrt(inliers)), p95"
    )
    precision_h: float = Field(default=0.0, description="precision_px in body heights")
    stabilised: bool = Field(default=False, description="keypoints corrected for the motion")

    @property
    def verified(self) -> bool:
        return self.measured_share >= MIN_MEASURED_SHARE

    @property
    def moved(self) -> bool:
        """Drift or tilt over the limits, or a textured background that failed to register on
        too many frames (a bump or a pan can hide in the frames that did not register)."""
        lost = self.verified and self.measured_share < MIN_STABILISE_SHARE
        return self.drift_h > MAX_DRIFT_H or self.rotation_deg > MAX_ROTATION_DEG or lost

    def refusal(self) -> str | None:
        """Why a moving camera cannot be stabilised, or ``None`` if it can."""
        if self.measured_share < MIN_STABILISE_SHARE:
            return f"only {self.measured_share:.0%} of frames registered to the reference"
        if self.precision_h > MAX_PRECISION_H:
            return f"registration precision {self.precision_px:.1f} px ({self.precision_h:.4f} h)"
        if self.scale_change > MAX_SCALE_CHANGE:
            return f"image scale changed by {self.scale_change:.1%}"
        return None

    def describe(self) -> str:
        text = (
            f"background moved {self.drift_px:.0f} px ({self.drift_h:.2f} body heights), "
            f"rotation up to {self.rotation_deg:.1f}°, "
            f"between {self.t_start:.2f} s and {self.t_end:.2f} s; "
            f"{self.measured_share:.0%} of frames registered"
        )
        if self.moved:
            why = self.refusal()
            text += (
                f"; stabilised (precision {self.precision_px:.2f} px)"
                if why is None
                else f"; not stabilised: {why}"
            )
        return text


def summarise(
    path: CameraPath, bbox: FloatArray, times: FloatArray, body_height_px: float
) -> CameraMotion:
    """Drift, rotation, scale and residual of ``path`` over the frames where the athlete is seen."""
    seen = path.registered
    ok = path.ok & seen
    # Drift measured at the corners and centre of the athlete's median box: a rotation about the
    # box centre moves its corners even when the centre stays put.
    x0, y0, x1, y1 = np.nanmedian(bbox[seen], axis=0)
    points = [(x0, y0), (x1, y0), (x0, y1), (x1, y1), ((x0 + x1) / 2, (y0 + y1) / 2)]
    drift = 0.0
    for p in points:
        shift = path.shift_px(np.array(p))[ok]
        if len(shift):
            drift = max(drift, float(np.hypot(*np.ptp(shift, axis=0))))
    idx = np.flatnonzero(seen)
    residual = float(np.percentile(path.residual_px[ok], 95)) if ok.any() else 0.0
    per_frame = path.residual_px[ok] / np.sqrt(np.maximum(path.inliers[ok], 1))
    precision = float(np.percentile(per_frame, 95)) if ok.any() else 0.0
    return CameraMotion(
        frames=int(seen.sum()),
        measured_share=round(int(ok.sum()) / max(int(seen.sum()), 1), 3),
        drift_px=round(drift, 1),
        drift_h=round(drift / body_height_px, 4),
        t_start=round(float(times[idx[0]]), 4),
        t_end=round(float(times[idx[-1]]), 4),
        rotation_deg=round(float(np.max(np.abs(path.rotation_deg()[ok]))) if ok.any() else 0.0, 2),
        scale_change=round(float(np.max(np.abs(path.scale()[ok] - 1))) if ok.any() else 0.0, 4),
        residual_px=round(residual, 2),
        precision_px=round(precision, 3),
        precision_h=round(precision / body_height_px, 5),
    )


def measure_camera_motion(
    video: Path, bbox: FloatArray, times: FloatArray, body_height_px: float
) -> tuple[CameraMotion, CameraPath]:
    """Background motion of ``video`` over the frames where the athlete is detected.

    ``bbox`` is the athlete box per decoded frame (``(N, 4)`` x0, y0, x1, y1 in upright pixels,
    NaN when not detected) and ``times`` the frame times, both aligned with ``iter_bgr_frames``.
    """
    path = register_background(video, bbox)
    return summarise(path, bbox, times, body_height_px), path


@dataclass(frozen=True)
class CameraCheck:
    """The camera motion of a clip and, when it was corrected, the stabilised keypoints."""

    motion: CameraMotion
    path: CameraPath
    steady: PoseSequence | None  # None: camera fixed (use the keypoints as they are) or refused

    @property
    def refused(self) -> bool:
        return self.motion.moved and self.steady is None


def check_camera(video: Path, raw: PoseSequence, body_height_px: float) -> CameraCheck:
    """Measure the camera motion behind ``raw`` and stabilise the keypoints when it moved and the
    registration is reliable. Shared by ``analyze`` and the ``events`` / ``metrics`` commands so
    they all see the same keypoints. Raises ``ValueError`` / ``VideoReadError`` if unmeasurable."""
    # Registration works on decoded-frame indices: keypoint rows are placed at their frame.
    n = int(raw.frame.max()) + 1
    bbox = np.full((n, 4), np.nan)
    times = np.full(n, np.nan)
    bbox[raw.frame], times[raw.frame] = raw.bbox, raw.t
    motion, path = measure_camera_motion(video, bbox, times, body_height_px)
    if not motion.moved or motion.refusal() is not None:
        return CameraCheck(motion, path, None)
    return CameraCheck(motion.model_copy(update={"stabilised": True}), path, stabilise(raw, path))
