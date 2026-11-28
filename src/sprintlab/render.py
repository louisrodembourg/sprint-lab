"""Overlay the athlete's skeleton on the video (visual debugging and demo GIFs).

The output keeps the original frame timestamps, so a variable-frame-rate source stays faithful.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import av
import cv2
import numpy as np

from sprintlab.events.model import StartEvents
from sprintlab.io.keypoints import PoseSequence, check_alignment
from sprintlab.io.video import UInt8Array, iter_bgr_frames
from sprintlab.pose.skeleton import LINKS, side_of

#: BGR colours per body side.
COLORS = {"left": (235, 140, 40), "right": (40, 140, 255), "center": (230, 230, 230)}
MIN_CONF = 0.3
_TIME_BASE = Fraction(1, 60000)


def draw_pose(
    image: UInt8Array,
    xy: np.ndarray,
    conf: np.ndarray,
    names: tuple[str, ...],
    min_conf: float = MIN_CONF,
) -> UInt8Array:
    """Draw one pose on a copy of ``image``; low-confidence keypoints and segments are skipped."""
    out = image.copy()
    scale = max(1, round(min(image.shape[:2]) / 360))
    index = {n: i for i, n in enumerate(names)}
    ok = (conf >= min_conf) & ~np.isnan(xy[:, 0])
    for a, b in LINKS:
        ia, ib = index.get(a), index.get(b)
        if ia is None or ib is None or not (ok[ia] and ok[ib]):
            continue
        side = side_of(a) if side_of(a) != "center" else side_of(b)
        pa_, pb_ = tuple(int(v) for v in xy[ia]), tuple(int(v) for v in xy[ib])
        cv2.line(out, pa_, pb_, COLORS[side], 2 * scale, cv2.LINE_AA)
    for i, name in enumerate(names):
        if ok[i]:
            center = tuple(int(v) for v in xy[i])
            cv2.circle(out, center, 3 * scale, COLORS[side_of(name)], -1, cv2.LINE_AA)
    return out


def render_overlay(
    video: Path, poses: PoseSequence, out: Path, events: StartEvents | None = None
) -> Path:
    """Write ``out`` (H.264) with the skeleton (and the current phase) on every frame."""
    check_alignment(video, poses)
    by_frame = {int(f): i for i, f in enumerate(poses.frame)}
    out.parent.mkdir(parents=True, exist_ok=True)
    with av.open(str(out), "w") as container:
        stream: av.VideoStream | None = None
        for index, t, image in iter_bgr_frames(video):
            h, w = (image.shape[0] // 2) * 2, (image.shape[1] // 2) * 2  # yuv420p needs even sizes
            image = image[:h, :w]
            if stream is None:
                new = container.add_stream("libx264", rate=60)
                new.width, new.height, new.pix_fmt = w, h, "yuv420p"
                new.time_base = _TIME_BASE
                new.codec_context.time_base = _TIME_BASE
                stream = new
            i = by_frame.get(index)
            if i is not None and poses.detected[i]:
                image = draw_pose(image, poses.xy[i], poses.conf[i], poses.keypoint_names)
            else:
                image = image.copy()
            label = f"frame {index}  t={t:.3f}s"  # frame index used by annotations and events
            if events is not None and (phase := events.phase_at(t)):
                label += f"  {phase}"
            scale = max(0.4, min(image.shape[:2]) / 720)
            org = (8, int(24 * scale) + 4)
            cv2.putText(
                image, label, org, cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), 4, cv2.LINE_AA
            )
            cv2.putText(
                image, label, org, cv2.FONT_HERSHEY_SIMPLEX, scale, (255, 255, 255), 1, cv2.LINE_AA
            )
            frame = av.VideoFrame.from_ndarray(image, format="bgr24")
            frame.pts, frame.time_base = round(t / _TIME_BASE), _TIME_BASE
            for packet in stream.encode(frame):
                container.mux(packet)
        if stream is not None:
            for packet in stream.encode():
                container.mux(packet)
    return out
