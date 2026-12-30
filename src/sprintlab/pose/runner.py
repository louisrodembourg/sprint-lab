"""Run a pose model on a whole video and keep only the athlete.

High-speed clips are read in two passes (ADR 0022): at about 30 fps to find the start, then every
frame of the start only. An 18 s clip at 240 fps holds 4,300 frames, 700 of which are the start.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

import numpy as np

from sprintlab.io.keypoints import MEASURED_FRAMES, PoseSequence
from sprintlab.io.video import iter_bgr_frames, probe_video, read_timestamps
from sprintlab.pose.base import Detection, FloatArray, PoseModel
from sprintlab.pose.tracking import IOU_LINK, iou, select_athlete

#: Clips captured at least this fast (real frames per second) are read in two passes.
FAST_FPS = 100.0
#: Rate of the first pass: the slowest rate the event detection is benchmarked at.
COARSE_FPS = 30.0
#: The start is read in full from this long before the set position (s)...
BEFORE_SET_S = 0.5
#: ...but at most this long before the front foot-off: at 30 fps the first movement can be taken for
#: the rise into the set position (seen on a real clip), the foot-off cannot. It leaves about 1.5 s
#: before the push; a longer hold is only reported shorter.
MAX_BEFORE_FOOT_OFF_S = 2.0
#: ...until this long after the fourth toe-off (s), several times the event errors at 30 fps
#: (docs/benchmarks/events-synthetic.md).
AFTER_STEPS_S = 0.3
#: Four contacts last about 0.95 s after the front foot-off: when the first pass misses some, the
#: window covers this long after it (s).
STEPS_S = 1.5


def run_pose(
    video: Path,
    model: PoseModel,
    progress: Callable[[int, int], None] | None = None,
    time_scale: float = 1.0,
    every_frame: bool = False,
) -> PoseSequence:
    """Estimate the athlete's keypoints on ``video`` (upright image coordinates), one row per frame.

    ``time_scale`` (real seconds per video second, < 1 for slow motion) serves the athlete
    selection, which measures limb speed in real time, and the choice of the two passes; the
    returned times stay in video time.

    With two passes, ``meta["measured_frames"]`` is the start, detected on every frame; elsewhere
    detections about 1/30 s apart are joined by straight lines, for display only
    (``PoseSequence.measured`` removes them). When the first pass finds no start, or with
    ``every_frame``, every frame is detected.
    """
    if time_scale <= 0:
        raise ValueError(f"time_scale must be positive, not {time_scale}")
    probe = probe_video(video)
    real_fps = probe.measured_fps / time_scale
    step = 1 if every_frame or real_fps < FAST_FPS else max(1, round(real_fps / COARSE_FPS))
    size = probe.display_size
    times = read_timestamps(video)
    n = times.size
    found: dict[int, list[Detection]] = {}
    total = len(range(0, n, step))

    def detect(start: int, stop: int, every: int) -> None:
        nonlocal size
        for index, _t, image in iter_bgr_frames(video, every, start, stop):
            if index in found:
                continue
            found[index] = model(image)
            size = (image.shape[1], image.shape[0])
            if progress is not None:
                progress(len(found), total)

    def sequence(athlete: Sequence[Detection | None], frames: np.ndarray) -> PoseSequence:
        k = len(model.keypoint_names)
        xy = np.full((len(frames), k, 2), np.nan)
        conf = np.zeros((len(frames), k))
        bbox = np.full((len(frames), 4), np.nan)
        for i, det in enumerate(athlete):
            if det is not None:
                xy[i], conf[i], bbox[i] = det.keypoints, det.scores, det.bbox
        meta = {
            "video": video.name,
            "image_size": list(size),
            "rotation_deg": probe.rotation_deg,
            "measured_fps": probe.measured_fps,
            "selection_time_scale": time_scale,  # analyze recomputes when it differs
            "n_people_max": max((len(d) for d in found.values()), default=0),
            **model.provenance,
        }
        return PoseSequence(frames, times[frames], xy, conf, bbox, model.keypoint_names, meta)

    detect(0, n, step)
    frames = np.arange(0, n, step, dtype=np.int64)
    athlete = select_athlete(
        [found[int(i)] for i in frames], [float(t) * time_scale for t in times[frames]], size
    )
    coarse = sequence(athlete, frames)
    if step == 1:
        return coarse

    every = np.arange(n, dtype=np.int64)
    window = _start_window(coarse, times, time_scale)
    if window is None:  # nothing to focus on: the whole clip, as at normal speed
        total = n
        detect(0, n, 1)
        real_times = [float(t) * time_scale for t in times]
        return sequence(select_athlete([found[int(i)] for i in every], real_times, size), every)

    first, stop = window
    total = len(set(found) | set(range(first, stop)))
    detect(first, stop, 1)
    joined = _joined(coarse, every)
    chosen: list[Detection | None] = [None] * n
    previous: FloatArray | None = None  # the athlete's box, at most `step` frames ago
    seen_at = first
    for i in range(first, stop):
        if i - seen_at > step:
            previous = None
        chosen[i] = det = _same_person(found[i], joined.bbox[i], previous)
        if det is not None:
            previous, seen_at = det.bbox, i
    full = sequence(chosen, every)
    outside = (every < first) | (every >= stop)
    full.xy[outside] = joined.xy[outside]
    full.conf[outside] = joined.conf[outside]
    full.bbox[outside] = joined.bbox[outside]
    full.meta[MEASURED_FRAMES] = [first, stop]
    return full


def _start_window(coarse: PoseSequence, times: FloatArray, scale: float) -> tuple[int, int] | None:
    """``[first, stop)`` frames of the start found in the first pass, None if there is none."""
    from sprintlab.events.detect import MAX_STEPS
    from sprintlab.events.pipeline import detect_events

    try:
        events = detect_events(replace(coarse, t=coarse.t * scale))
    except ValueError:
        return None
    front = events.get("front_foot_off")
    if front is None or not events.contacts:
        return None
    end = events.contacts[-1].toe_off.t + AFTER_STEPS_S
    if len(events.contacts) < MAX_STEPS:
        end = max(end, front.t + STEPS_S)
    real = times * scale
    begin = max(events.set_window[0] - BEFORE_SET_S, front.t - MAX_BEFORE_FOOT_OFF_S)
    first = int(np.searchsorted(real, begin))
    return first, int(np.searchsorted(real, end, side="right"))


def _joined(coarse: PoseSequence, frames: np.ndarray) -> PoseSequence:
    """``coarse`` on every frame: linear between two consecutive detections, else undetected."""
    right = np.clip(np.searchsorted(coarse.frame, frames), 0, len(coarse) - 1)
    left = np.where(coarse.frame[right] == frames, right, np.maximum(right - 1, 0))
    span = np.maximum(coarse.frame[right] - coarse.frame[left], 1)
    u = np.clip((frames - coarse.frame[left]) / span, 0.0, 1.0)
    past_end = frames > coarse.frame[-1]
    xy = coarse.xy[left] + u[:, None, None] * (coarse.xy[right] - coarse.xy[left])
    bbox = coarse.bbox[left] + u[:, None] * (coarse.bbox[right] - coarse.bbox[left])
    conf = np.minimum(coarse.conf[left], coarse.conf[right])
    lost = np.isnan(bbox[:, 0]) | past_end
    xy[lost], conf[lost], bbox[lost] = np.nan, 0.0, np.nan
    return replace(coarse, frame=frames, t=np.zeros(len(frames)), xy=xy, conf=conf, bbox=bbox)


def _same_person(
    people: Sequence[Detection], joined: FloatArray, previous: FloatArray | None
) -> Detection | None:
    """The athlete among ``people``: close to the box ``joined`` from the first pass (when it saw
    them there), and the closest to their ``previous`` box, as the tracker links detections."""
    if not np.isnan(joined[0]):
        people = [d for d in people if iou(d.bbox, joined) >= IOU_LINK]
    elif previous is None:
        return None
    near = joined if previous is None else previous
    best = max(people, key=lambda d: iou(d.bbox, near), default=None)
    return best if best is not None and iou(best.bbox, near) >= IOU_LINK else None
