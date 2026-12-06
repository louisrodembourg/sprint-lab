"""Run a pose model on a whole video and keep only the athlete."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import numpy as np

from sprintlab.io.keypoints import PoseSequence
from sprintlab.io.video import iter_bgr_frames, probe_video
from sprintlab.pose.base import Detection, PoseModel
from sprintlab.pose.tracking import select_athlete


def run_pose(
    video: Path,
    model: PoseModel,
    progress: Callable[[int, int], None] | None = None,
    time_scale: float = 1.0,
) -> PoseSequence:
    """Estimate the athlete's keypoints on every frame of ``video`` (upright image coordinates).

    ``time_scale`` (real seconds per video second, < 1 for slow motion) only serves the athlete
    selection, which measures limb speed in real time; the returned times stay in video time.
    """
    if time_scale <= 0:
        raise ValueError(f"time_scale must be positive, not {time_scale}")
    probe = probe_video(video)
    frames: list[int] = []
    times: list[float] = []
    per_frame: list[list[Detection]] = []
    image_size = probe.display_size
    for index, t, image in iter_bgr_frames(video):
        frames.append(index)
        times.append(t)
        per_frame.append(model(image))
        image_size = (image.shape[1], image.shape[0])
        if progress is not None:
            progress(index + 1, probe.n_frames)

    athlete = select_athlete(per_frame, [t * time_scale for t in times], image_size)
    k = len(model.keypoint_names)
    n = len(frames)
    xy = np.full((n, k, 2), np.nan)
    conf = np.zeros((n, k))
    bbox = np.full((n, 4), np.nan)
    for i, det in enumerate(athlete):
        if det is not None:
            xy[i], conf[i], bbox[i] = det.keypoints, det.scores, det.bbox
    return PoseSequence(
        frame=np.asarray(frames, dtype=np.int64),
        t=np.asarray(times, dtype=np.float64),
        xy=xy,
        conf=conf,
        bbox=bbox,
        keypoint_names=model.keypoint_names,
        meta={
            "video": video.name,
            "image_size": list(image_size),
            "rotation_deg": probe.rotation_deg,
            "measured_fps": probe.measured_fps,
            "selection_time_scale": time_scale,  # analyze recomputes when it differs
            "n_people_max": max((len(d) for d in per_frame), default=0),
            **model.provenance,
        },
    )
