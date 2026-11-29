"""H.264 re-encodes of a clip: the skeleton overlay (visual checks, demo GIFs) and the plain
browser proxy of the web app (iPhone HEVC / .mov is not playable everywhere).

Both keep the decoded-frame timestamps of ``sprintlab.io.video`` (relative to the first frame), so
a variable-frame-rate source stays faithful and ``t`` in the reports is the player's current time.
"""

from __future__ import annotations

from collections.abc import Callable
from fractions import Fraction
from pathlib import Path

import av
import cv2
import numpy as np

from sprintlab.events.model import StartEvents
from sprintlab.io.keypoints import PoseSequence, check_alignment
from sprintlab.io.video import UInt8Array, VideoReadError, iter_bgr_frames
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


FrameFn = Callable[[int, float, UInt8Array], UInt8Array]


def encode_h264(
    video: Path, out: Path, draw: FrameFn | None = None, max_height: int | None = None
) -> Path:
    """Re-encode the upright frames of ``video`` to ``out`` (H.264, yuv420p, MP4 fast start),
    each frame at its original timestamp; ``draw`` edits a frame, ``max_height`` downscales."""
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".part")  # never leave a truncated file under the final name
    try:
        with av.open(str(tmp), "w", format="mp4", options={"movflags": "+faststart"}) as container:
            stream: av.VideoStream | None = None
            size = (0, 0)
            for index, t, image in iter_bgr_frames(video):
                if draw is not None:
                    image = draw(index, t, image)
                if stream is None:
                    h, w = image.shape[:2]
                    if max_height is not None and h > max_height:
                        w, h = round(w * max_height / h), max_height
                    size = (w // 2) * 2, (h // 2) * 2  # yuv420p needs even sizes
                    new = container.add_stream("libx264", rate=60)
                    new.width, new.height, new.pix_fmt = size[0], size[1], "yuv420p"
                    new.time_base = _TIME_BASE
                    new.codec_context.time_base = _TIME_BASE
                    stream = new
                if image.shape[1::-1] != size:
                    image = cv2.resize(image, size, interpolation=cv2.INTER_AREA).astype(np.uint8)
                frame = av.VideoFrame.from_ndarray(np.ascontiguousarray(image), format="bgr24")
                frame.pts, frame.time_base = round(t / _TIME_BASE), _TIME_BASE
                for packet in stream.encode(frame):
                    container.mux(packet)
            if stream is not None:
                for packet in stream.encode():
                    container.mux(packet)
        if stream is None:
            raise VideoReadError(f"no decodable video frames in {video}")
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    tmp.replace(out)
    return out


#: Height of the web proxy: enough for the player, light to stream and seek.
PROXY_HEIGHT = 1080


def make_proxy(video: Path, out: Path, max_height: int = PROXY_HEIGHT) -> Path:
    """Browser-playable copy of ``video`` (H.264, upright, original frame times)."""
    return encode_h264(video, out, max_height=max_height)


def render_overlay(
    video: Path, poses: PoseSequence, out: Path, events: StartEvents | None = None
) -> Path:
    """Write ``out`` (H.264) with the skeleton (and the current phase) on every frame."""
    check_alignment(video, poses)
    by_frame = {int(f): i for i, f in enumerate(poses.frame)}

    def draw(index: int, t: float, image: UInt8Array) -> UInt8Array:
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
        cv2.putText(image, label, org, cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), 4, cv2.LINE_AA)
        cv2.putText(
            image, label, org, cv2.FONT_HERSHEY_SIMPLEX, scale, (255, 255, 255), 1, cv2.LINE_AA
        )
        return image

    return encode_h264(video, out, draw)
