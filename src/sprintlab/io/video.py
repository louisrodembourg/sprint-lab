"""Video probing and frame iteration based on real presentation timestamps (PTS).

Phones frequently record with a *variable* frame rate: the nominal "60 fps" can hide irregular
intervals and dropped frames. Every time-based metric (contact time, push time) therefore uses the
PTS of each decoded frame, never ``frame_index / fps``.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import av
import numpy as np
import numpy.typing as npt
from pydantic import BaseModel, ConfigDict

FloatArray = npt.NDArray[np.float64]
UInt8Array = npt.NDArray[np.uint8]

#: An interval longer than this multiple of the median interval counts as a dropped frame.
DROP_FACTOR = 1.5


class VideoProbe(BaseModel):
    """Container-level and timing information about a video file."""

    model_config = ConfigDict(frozen=True)

    path: str
    codec: str
    width: int
    height: int
    rotation_deg: int
    n_frames: int
    duration_s: float
    nominal_fps: float | None
    measured_fps: float
    fps_jitter: float
    dropped_frames: int
    has_audio: bool

    @property
    def display_size(self) -> tuple[int, int]:
        """(width, height) after applying the rotation metadata."""
        if self.rotation_deg % 180 == 0:
            return self.width, self.height
        return self.height, self.width

    @property
    def is_landscape(self) -> bool:
        w, h = self.display_size
        return w >= h


@dataclass(frozen=True, slots=True)
class TimingStats:
    measured_fps: float
    fps_jitter: float
    dropped_frames: int


def timing_stats(timestamps: FloatArray) -> TimingStats:
    """Frame-rate statistics from frame timestamps in seconds.

    ``fps_jitter`` is the coefficient of variation of frame intervals (0 for a perfectly constant
    frame rate). ``dropped_frames`` estimates missing frames from intervals longer than
    ``DROP_FACTOR`` x the median interval.
    """
    if timestamps.size < 2:
        raise ValueError("at least two frames are needed to measure a frame rate")
    dt = np.diff(np.sort(timestamps))
    dt = dt[dt > 0]
    if dt.size == 0:
        raise ValueError("timestamps do not increase")
    median_dt = float(np.median(dt))
    long_gaps = dt[dt > DROP_FACTOR * median_dt]
    dropped = int(np.sum(np.round(long_gaps / median_dt) - 1))
    return TimingStats(
        measured_fps=1.0 / median_dt,
        fps_jitter=float(np.std(dt) / np.mean(dt)),
        dropped_frames=dropped,
    )


def read_timestamps(path: Path) -> FloatArray:
    """PTS of every video frame, in seconds, from the first frame (t0 = 0)."""
    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        times = [
            float(packet.pts * packet.time_base)
            for packet in container.demux(stream)
            if packet.pts is not None and packet.time_base is not None
        ]
    if not times:
        raise ValueError(f"no video frames found in {path}")
    ts: FloatArray = np.sort(np.asarray(times, dtype=np.float64))
    out: FloatArray = ts - ts[0]
    return out


def probe_video(path: Path) -> VideoProbe:
    """Read container metadata and measure the real frame rate from packet timestamps."""
    timestamps = read_timestamps(path)
    stats = timing_stats(timestamps)
    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        rotation = 0
        for frame in container.decode(stream):
            rotation = int(frame.rotation)
            break
        nominal = float(stream.average_rate) if stream.average_rate else None
        has_audio = len(container.streams.audio) > 0
        codec = stream.codec_context.name
        width, height = stream.codec_context.width, stream.codec_context.height
    duration = float(timestamps[-1]) + 1.0 / stats.measured_fps
    return VideoProbe(
        path=str(path),
        codec=codec,
        width=width,
        height=height,
        rotation_deg=rotation % 360,
        n_frames=int(timestamps.size),
        duration_s=duration,
        nominal_fps=nominal,
        measured_fps=stats.measured_fps,
        fps_jitter=stats.fps_jitter,
        dropped_frames=stats.dropped_frames,
        has_audio=has_audio,
    )


def iter_gray_frames(path: Path, every: int = 1) -> Iterator[tuple[int, float, UInt8Array]]:
    """Yield ``(frame_index, t_seconds, gray_image)`` for every ``every``-th frame.

    ``t_seconds`` is the frame PTS relative to the first frame.
    """
    if every < 1:
        raise ValueError("every must be >= 1")
    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        t0: float | None = None
        for index, frame in enumerate(container.decode(stream)):
            if frame.pts is None or frame.time_base is None:
                continue
            t = float(frame.pts * frame.time_base)
            if t0 is None:
                t0 = t
            if index % every:
                continue
            gray = np.asarray(frame.to_ndarray(format="gray"), dtype=np.uint8)
            yield index, t - t0, gray
