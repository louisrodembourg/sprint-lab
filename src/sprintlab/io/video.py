"""Video probing and frame iteration based on real presentation timestamps (PTS).

Phones frequently record with a *variable* frame rate: the nominal "60 fps" can hide irregular
intervals and dropped frames. Every time-based metric (contact time, push time) therefore uses the
PTS of each decoded frame, never ``frame_index / fps``.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import av
import av.error
import numpy as np
import numpy.typing as npt
from av.container import InputContainer
from pydantic import BaseModel, ConfigDict

FloatArray = npt.NDArray[np.float64]
UInt8Array = npt.NDArray[np.uint8]

#: An interval longer than this multiple of the median interval counts as a dropped frame.
DROP_FACTOR = 1.5


class VideoReadError(ValueError):
    """The file cannot be decoded as a usable video (no stream, corrupt, single frame...)."""


def decodable_audio_index(container: InputContainer) -> int | None:
    """Index of the first audio stream FFmpeg can decode, or None.

    iPhones write a spatial-audio track (no FFmpeg decoder) before the standard AAC one.
    """
    for i, stream in enumerate(container.streams.audio):
        if stream.codec_context is not None:
            return i
    return None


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

    ``dropped_frames`` estimates missing frames from intervals longer than ``DROP_FACTOR`` x the
    median interval. ``fps_jitter`` is the coefficient of variation of the *remaining* intervals
    (0 for a perfectly constant rate), so a dropped frame is not counted twice as jitter.
    """
    if timestamps.size < 2:
        raise VideoReadError("at least two frames are needed to measure a frame rate")
    dt = np.diff(np.sort(timestamps))
    dt = dt[dt > 0]
    if dt.size == 0:
        raise VideoReadError("timestamps do not increase")
    median_dt = float(np.median(dt))
    is_gap = dt > DROP_FACTOR * median_dt
    dropped = int(np.sum(np.round(dt[is_gap] / median_dt) - 1))
    regular = dt[~is_gap]
    return TimingStats(
        measured_fps=1.0 / median_dt,
        fps_jitter=float(np.std(regular) / np.mean(regular)),
        dropped_frames=dropped,
    )


@contextmanager
def _open_video(path: Path) -> Iterator[tuple[InputContainer, av.VideoStream]]:
    """Open ``path`` and its first video stream, turning decoding failures into VideoReadError."""
    try:
        container = av.open(str(path))
    except av.error.FFmpegError as exc:
        raise VideoReadError(f"cannot open {path}: {exc}") from exc
    try:
        if not container.streams.video:
            raise VideoReadError(f"no video stream in {path}")
        yield container, container.streams.video[0]
    except av.error.FFmpegError as exc:
        raise VideoReadError(f"cannot decode {path}: {exc}") from exc
    finally:
        container.close()


def _decoded_frames(path: Path) -> Iterator[tuple[int, float, av.VideoFrame]]:
    """Single source of truth for frame timing: ``(index, t, frame)`` over *decoded* frames.

    Timestamps come from decoded frames (not packets) so that frames discarded by the decoder
    (edit lists of trimmed clips, leading B-frames) are never counted. ``t`` is relative to the
    first decoded frame; ``index`` counts only yielded frames.

    Empty packets that carry a timestamp are "repeat previous frame" markers (e.g. Theora): they
    hold no new image, are skipped, and therefore show up as dropped frames in the timing stats.
    """
    with _open_video(path) as (container, stream):
        t0: float | None = None
        index = 0
        for packet in container.demux(stream):
            if packet.size == 0 and packet.pts is not None:
                continue  # duplicate-frame marker; the final empty packet (pts None) flushes
            for frame in packet.decode():
                if frame.pts is None or frame.time_base is None:
                    continue
                t = float(frame.pts * frame.time_base)
                if t0 is None:
                    t0 = t
                yield index, t - t0, frame
                index += 1


def read_timestamps(path: Path) -> FloatArray:
    """Presentation time of every decoded frame, in seconds, relative to the first one."""
    times = [t for _, t, _ in _decoded_frames(path)]
    if not times:
        raise VideoReadError(f"no decodable video frames in {path}")
    out: FloatArray = np.asarray(times, dtype=np.float64)
    return out


def probe_video(path: Path) -> VideoProbe:
    """Read container metadata and measure the real frame rate from decoded-frame timestamps."""
    rotation = 0
    times: list[float] = []
    for index, t, frame in _decoded_frames(path):
        if index == 0:
            rotation = int(frame.rotation)
        times.append(t)
    timestamps = np.asarray(times, dtype=np.float64)
    stats = timing_stats(timestamps)
    with _open_video(path) as (container, stream):
        nominal = float(stream.average_rate) if stream.average_rate else None
        has_audio = decodable_audio_index(container) is not None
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
    """Yield ``(frame_index, t_seconds, gray_image)`` for every ``every``-th decoded frame.

    Indices and times are identical to ``read_timestamps``. Images are returned as stored, **not
    rotated** by the display matrix (see ``VideoProbe.rotation_deg``): consumers that need upright
    frames (pose estimation) must apply the rotation themselves.
    """
    if every < 1:
        raise ValueError("every must be >= 1")
    for index, t, frame in _decoded_frames(path):
        if index % every == 0:
            yield index, t, np.asarray(frame.to_ndarray(format="gray"), dtype=np.uint8)


def to_upright(image: UInt8Array, rotation_deg: int) -> UInt8Array:
    """Apply a display-matrix rotation (counter-clockwise degrees, like ``VideoFrame.rotation``)."""
    if rotation_deg % 90:
        raise ValueError(f"unsupported rotation {rotation_deg} (multiples of 90 only)")
    out: UInt8Array = np.ascontiguousarray(np.rot90(image, k=(rotation_deg // 90) % 4))
    return out


def iter_bgr_frames(
    path: Path, every: int = 1, start: int = 0, stop: int | None = None
) -> Iterator[tuple[int, float, UInt8Array]]:
    """Yield ``(frame_index, t_seconds, bgr_image)`` with images rotated **upright**.

    Indices and times are identical to ``read_timestamps``; pose estimation uses this. Only frames
    whose index is a multiple of ``every`` in ``[start, stop)`` are converted and returned.
    """
    if every < 1:
        raise ValueError("every must be >= 1")
    for index, t, frame in _decoded_frames(path):
        if stop is not None and index >= stop:
            return
        if index >= start and index % every == 0:
            bgr = np.asarray(frame.to_ndarray(format="bgr24"), dtype=np.uint8)
            yield index, t, to_upright(bgr, int(frame.rotation))


def read_audio(path: Path) -> tuple[FloatArray, FloatArray, int] | None:
    """Mono audio aligned on the video clock: ``(t, samples, sample_rate)`` or None if no audio.

    ``t`` is relative to the first decoded *video* frame, i.e. the same time base as every
    keypoint and event, so a clap can be compared directly with the first movement.
    """
    with _open_video(path) as (container, _):
        if decodable_audio_index(container) is None:
            return None
    t0 = None
    for _, _, vframe in _decoded_frames(path):
        if vframe.pts is not None and vframe.time_base is not None:
            t0 = float(vframe.pts * vframe.time_base)
        break
    if t0 is None:
        return None
    chunks: list[FloatArray] = []
    starts: list[float] = []
    rate = 0
    with _open_video(path) as (container, _):
        index = decodable_audio_index(container)
        if index is None:
            return None
        for aframe in container.decode(container.streams.audio[index]):
            data = aframe.to_ndarray().astype(np.float64)
            channels = len(aframe.layout.channels)
            if aframe.format.is_planar:  # (channels, samples)
                mono = data.mean(axis=0)
            else:  # packed: (1, samples * channels), interleaved
                mono = data.reshape(-1, channels).mean(axis=1)
            if aframe.pts is None or aframe.time_base is None:
                continue
            rate = aframe.sample_rate
            starts.append(float(aframe.pts * aframe.time_base))
            chunks.append(mono)
    if not chunks or rate == 0:
        return None
    t = np.concatenate([s + np.arange(c.size) / rate for s, c in zip(starts, chunks, strict=True)])
    return t - t0, np.concatenate(chunks), rate
