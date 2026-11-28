"""Select the athlete among all detected people (other lanes, coaches, spectators).

Detections are linked into tracks by bounding-box overlap between consecutive frames. The athlete
is the track that is present longest, largest in the image and whose **limbs move the most**
relative to body size: limb motion separates a sprinter (or a treadmill runner) from a larger but
static coach or spectator. Tracks whose box is mostly cut by the image border are penalised.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

from sprintlab.pose.base import Detection, FloatArray

IOU_LINK = 0.3
#: Only keypoints above this confidence count for limb motion (hallucinated joints jitter).
MOTION_MIN_CONF = 0.5
MAX_GAP_FRAMES = 5
STITCH_IOU = 0.2
STITCH_MAX_CENTER_DIST = 0.5  # in body heights


def iou(a: FloatArray, b: FloatArray) -> float:
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x1 - x0) * max(0.0, y1 - y0)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return float(inter / union) if union > 0 else 0.0


@dataclass
class Track:
    track_id: int
    frames: list[int] = field(default_factory=list)
    detections: list[Detection] = field(default_factory=list)

    @property
    def last_bbox(self) -> FloatArray:
        return self.detections[-1].bbox

    def limb_motion(self) -> float:
        """Median frame-to-frame displacement of *confident* keypoints, relative to box height.

        Low-confidence keypoints are ignored: on a partially visible or static person they are
        hallucinated and jitter from frame to frame, which would look like motion.
        """
        if len(self.detections) < 2:
            return 0.0
        kp = np.stack([d.keypoints for d in self.detections])
        sc = np.stack([d.scores for d in self.detections])
        heights = np.array([d.height for d in self.detections])
        both = (sc[1:] >= MOTION_MIN_CONF) & (sc[:-1] >= MOTION_MIN_CONF)
        dist = np.linalg.norm(np.diff(kp, axis=0), axis=-1)
        n_ok = both.sum(axis=1)
        valid = n_ok > 0
        if not valid.any():
            return 0.0
        step = (dist * both).sum(axis=1)[valid] / n_ok[valid]
        rel = step / np.maximum(heights[1:][valid], 1e-6)
        return float(np.median(rel))

    def mean_confidence(self) -> float:
        return float(np.mean([d.scores.mean() for d in self.detections]))

    def border_fraction(self, image_size: tuple[int, int] | None) -> float:
        """Fraction of frames where the box touches the image border (truncated body)."""
        if image_size is None:
            return 0.0
        w, h = image_size
        margin = 2.0
        touches = [
            d.bbox[0] <= margin
            or d.bbox[1] <= margin
            or d.bbox[2] >= w - margin
            or d.bbox[3] >= h - margin
            for d in self.detections
        ]
        return float(np.mean(touches))

    def score(self, image_size: tuple[int, int] | None = None) -> float:
        """Presence x height x (limb motion + floor) x mean confidence x border penalty."""
        median_h = float(np.median([d.height for d in self.detections]))
        motion = self.limb_motion() + 1e-3  # floor so single-frame tracks still rank by size
        penalty = 1.0 - 0.8 * self.border_fraction(image_size)
        return len(self.frames) * median_h * motion * self.mean_confidence() * penalty


def build_tracks(per_frame: Sequence[Sequence[Detection]]) -> list[Track]:
    """Greedy IoU linking of detections across frames (gaps up to ``MAX_GAP_FRAMES``)."""
    tracks: list[Track] = []
    for frame_idx, detections in enumerate(per_frame):
        candidates = [t for t in tracks if frame_idx - t.frames[-1] <= MAX_GAP_FRAMES]
        pairs = sorted(
            (
                (iou(t.last_bbox, d.bbox), ti, di)
                for ti, t in enumerate(candidates)
                for di, d in enumerate(detections)
            ),
            reverse=True,
        )
        used_t: set[int] = set()
        used_d: set[int] = set()
        for overlap, ti, di in pairs:
            if overlap < IOU_LINK or ti in used_t or di in used_d:
                continue
            candidates[ti].frames.append(frame_idx)
            candidates[ti].detections.append(detections[di])
            used_t.add(ti)
            used_d.add(di)
        for di, d in enumerate(detections):
            if di not in used_d:
                tracks.append(Track(track_id=len(tracks), frames=[frame_idx], detections=[d]))
    return tracks


def select_athlete(
    per_frame: Sequence[Sequence[Detection]], image_size: tuple[int, int] | None = None
) -> list[Detection | None]:
    """The athlete's detection for every frame (``None`` where the athlete is not detected).

    ``image_size`` is ``(width, height)``; when given, truncated tracks are penalised.
    """
    out: list[Detection | None] = [None] * len(per_frame)
    tracks = build_tracks(per_frame)
    if not tracks:
        return out
    best = max(tracks, key=lambda t: t.score(image_size))
    for frame_idx, det in zip(best.frames, best.detections, strict=True):
        out[frame_idx] = det
    _propagate(per_frame, out, order=range(len(per_frame)))
    _propagate(per_frame, out, order=range(len(per_frame) - 1, -1, -1))
    return out


def _matches(last: Detection, candidate: Detection) -> bool:
    """Same person: overlapping boxes, or centres closer than half a body height."""
    if iou(last.bbox, candidate.bbox) >= STITCH_IOU:
        return True
    dist = float(np.linalg.norm(last.center - candidate.center))
    return dist <= STITCH_MAX_CENTER_DIST * max(last.height, 1.0)


def _propagate(
    per_frame: Sequence[Sequence[Detection]],
    out: list[Detection | None],
    order: range,
) -> None:
    """Fill frames outside the chosen track from the athlete's last known box.

    The IoU tracker splits a track when detection drops out for a few frames (occlusion, blur);
    this re-attaches the later fragments of the same athlete instead of losing them.
    """
    last: Detection | None = None
    for frame_idx in order:
        current = out[frame_idx]
        if current is not None:
            last = current
            continue
        if last is None:
            continue
        ref = last
        candidates = [d for d in per_frame[frame_idx] if _matches(ref, d)]
        if candidates:
            chosen = max(candidates, key=lambda d: iou(ref.bbox, d.bbox))
            out[frame_idx] = chosen
            last = chosen
