"""Detect a moving camera (hand-held, panning, following the athlete) from the video background.

Every event and distance assumes a **fixed camera**: if the phone pans, the whole body appears to
move in the image and a still set position looks like a start. A hand-held clip once produced
"set position held 0.03 s" for a set actually held 0.8 s (ADR 0008).

Method: Shi-Tomasi corners on the background (athlete bounding box masked out, with a margin) are
tracked to the next frame with pyramidal Lucas-Kanade; the frame-to-frame camera shift is the
**median** flow (robust to other runners and to a few bad tracks). Shifts are accumulated over the
frames where the athlete is visible and the camera is flagged as moving when the background
drifted by more than ``MAX_DRIFT_H`` body heights. Phase correlation was rejected: the masked box
sits at the same place in both frames and biases the estimate towards zero shift.
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import numpy.typing as npt
from pydantic import BaseModel, ConfigDict

from sprintlab.io.video import iter_bgr_frames

FloatArray = npt.NDArray[np.float64]

#: Frames are downscaled to this width: enough for sub-pixel KLT, fast on a laptop CPU.
WORK_WIDTH = 480
#: Margin added around the athlete bounding box, as a fraction of its size (limbs, blur, shadow).
MASK_MARGIN = 0.25
#: Fewer tracked background points than this: the shift of that frame is not measurable.
MIN_POINTS = 12
#: Below this share of measurable frames the camera stability is reported as unverified.
MIN_MEASURED_SHARE = 0.5
#: Background drift (peak-to-peak, in athlete body heights) above which the camera moved. A
#: tripod drifts < 0.005 h; the set-position noise band of event detection is 0.01 h.
MAX_DRIFT_H = 0.03


class CameraMotion(BaseModel):
    """How much the background moved while the athlete was visible."""

    model_config = ConfigDict(frozen=True)

    frames: int
    measured_share: float
    drift_px: float
    drift_h: float
    t_start: float
    t_end: float

    @property
    def verified(self) -> bool:
        return self.measured_share >= MIN_MEASURED_SHARE

    @property
    def moved(self) -> bool:
        return self.drift_h > MAX_DRIFT_H

    def describe(self) -> str:
        return (
            f"background moved {self.drift_px:.0f} px ({self.drift_h:.2f} body heights) "
            f"between {self.t_start:.2f} s and {self.t_end:.2f} s; "
            f"{self.measured_share:.0%} of frames measurable"
        )


def _mask(shape: tuple[int, int], box: FloatArray | None, scale: float) -> npt.NDArray[np.uint8]:
    mask = np.full(shape, 255, dtype=np.uint8)
    if box is None or np.isnan(box).any():
        return mask
    x0, y0, x1, y1 = box * scale
    mx, my = MASK_MARGIN * (x1 - x0), MASK_MARGIN * (y1 - y0)
    r0, r1 = max(0, int(y0 - my)), min(shape[0], int(np.ceil(y1 + my)))
    c0, c1 = max(0, int(x0 - mx)), min(shape[1], int(np.ceil(x1 + mx)))
    mask[r0:r1, c0:c1] = 0
    return mask


def frame_shift(
    prev: npt.NDArray[np.uint8],
    nxt: npt.NDArray[np.uint8],
    mask_prev: npt.NDArray[np.uint8],
    mask_next: npt.NDArray[np.uint8],
) -> FloatArray | None:
    """Median background flow (dx, dy) from ``prev`` to ``nxt`` in pixels, None if unmeasurable."""
    pts = cv2.goodFeaturesToTrack(
        prev, maxCorners=300, qualityLevel=0.01, minDistance=7, mask=mask_prev
    )
    if pts is None or len(pts) < MIN_POINTS:
        return None
    moved, status, _ = cv2.calcOpticalFlowPyrLK(prev, nxt, pts, None, winSize=(21, 21), maxLevel=3)
    ok = status.ravel() == 1
    a, b = pts.reshape(-1, 2)[ok], moved.reshape(-1, 2)[ok]
    inside = mask_next[
        np.clip(b[:, 1].astype(int), 0, mask_next.shape[0] - 1),
        np.clip(b[:, 0].astype(int), 0, mask_next.shape[1] - 1),
    ]
    a, b = a[inside > 0], b[inside > 0]
    if len(a) < MIN_POINTS:
        return None
    shift: FloatArray = np.median(b - a, axis=0).astype(np.float64)
    return shift


def measure_camera_motion(video: Path, bbox: FloatArray, body_height_px: float) -> CameraMotion:
    """Background drift of ``video`` over the frames where the athlete is detected.

    ``bbox`` is the athlete box per decoded frame (``(N, 4)`` x0, y0, x1, y1 in upright pixels,
    NaN when not detected), aligned with ``iter_bgr_frames``.
    """
    detected = np.flatnonzero(~np.isnan(bbox[:, 0]))
    if detected.size < 2:
        raise ValueError("athlete detected on fewer than 2 frames")
    first, last = int(detected[0]), int(detected[-1])
    shifts: list[FloatArray] = []
    measured = 0
    prev: npt.NDArray[np.uint8] | None = None
    prev_mask: npt.NDArray[np.uint8] | None = None
    times: list[float] = []
    scale = 1.0
    for i, t, bgr in iter_bgr_frames(video):
        if i < first:
            continue
        if i > last:
            break
        scale = WORK_WIDTH / bgr.shape[1]
        small = cv2.resize(bgr, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        gray: npt.NDArray[np.uint8] = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype(np.uint8)
        mask = _mask(gray.shape, bbox[i] if i < len(bbox) else None, scale)
        times.append(t)
        if prev is not None and prev_mask is not None:
            s = frame_shift(prev, gray, prev_mask, mask)
            if s is None:
                shifts.append(np.zeros(2))
            else:
                measured += 1
                shifts.append(s / scale)  # back to full-resolution pixels
        prev, prev_mask = gray, mask
    if not shifts:
        raise ValueError("fewer than 2 decodable frames with the athlete")
    path = np.cumsum(np.vstack([np.zeros(2), *shifts]), axis=0)
    drift = float(np.hypot(*np.ptp(path, axis=0)))
    return CameraMotion(
        frames=len(times),
        measured_share=round(measured / len(shifts), 3),
        drift_px=round(drift, 1),
        drift_h=round(drift / body_height_px, 4),
        t_start=round(times[0], 4),
        t_end=round(times[-1], 4),
    )
