"""Synthetic videos with exactly known timing and content (no real video in the repo)."""

from __future__ import annotations

from collections.abc import Sequence
from fractions import Fraction
from pathlib import Path

import av
import numpy as np

TIME_BASE = Fraction(1, 60000)


def checkerboard(height: int, width: int, cell: int, level: int = 255) -> np.ndarray:
    yy, xx = np.mgrid[0:height, 0:width]
    board = (((yy // cell) + (xx // cell)) % 2 * level).astype(np.uint8)
    return np.repeat(board[:, :, None], 3, axis=2)


def write_video(
    path: Path,
    intervals_s: Sequence[float],
    *,
    width: int = 320,
    height: int = 180,
    frame: np.ndarray | None = None,
    audio: bool | np.ndarray = False,
    start_s: float = 0.0,
    rotation_deg: int = 0,
    frames: Sequence[np.ndarray] | None = None,
) -> Path:
    """Write an H.264 video whose frame k is shown at ``sum(intervals_s[:k])`` seconds.

    ``len(intervals_s) + 1`` frames are written. ``frame`` (H x W x 3, uint8) is the image content;
    by default a sharp checkerboard. ``start_s`` offsets the first PTS; ``rotation_deg`` writes a
    display-matrix rotation (counter-clockwise), as phones do for portrait videos. ``audio`` is
    ``True`` (silence) or mono float samples at 48 kHz aligned on the first video frame.
    ``frames`` gives one image per frame instead (e.g. a panning camera).
    """
    img = checkerboard(height, width, cell=8) if frame is None else frame
    if frames is not None:
        if len(frames) != len(intervals_s) + 1:
            raise ValueError("frames must have len(intervals_s) + 1 images")
        img = frames[0]
    ticks = [round(start_s / TIME_BASE)]
    for dt in intervals_s:
        ticks.append(ticks[-1] + round(dt / TIME_BASE))
    with av.open(str(path), "w") as container:
        stream = container.add_stream("libx264", rate=60)
        stream.width, stream.height, stream.pix_fmt = img.shape[1], img.shape[0], "yuv420p"
        stream.time_base = TIME_BASE
        stream.codec_context.time_base = TIME_BASE  # keep sub-1/60 s timestamps exact
        if rotation_deg:
            stream.set_display_rotation(rotation_deg)
        has_audio = isinstance(audio, np.ndarray) or bool(audio)
        astream = container.add_stream("aac", rate=48000) if has_audio else None
        for k, pts in enumerate(ticks):
            image = img if frames is None else frames[k]
            vf = av.VideoFrame.from_ndarray(image, format="rgb24")
            vf.pts, vf.time_base = pts, TIME_BASE
            for packet in stream.encode(vf):
                container.mux(packet)
        for packet in stream.encode():
            container.mux(packet)
        if astream is not None:
            duration = float((ticks[-1] - ticks[0]) * TIME_BASE)
            if isinstance(audio, np.ndarray):
                samples = audio.astype(np.float32)[None, :]
            else:
                samples = np.zeros((1, int(48000 * duration)), dtype=np.float32)
            astream.time_base = Fraction(1, 48000)
            for start in range(0, samples.shape[1], 1024):  # AAC encodes 1024-sample frames
                af = av.AudioFrame.from_ndarray(
                    np.ascontiguousarray(samples[:, start : start + 1024]),
                    format="fltp",
                    layout="mono",
                )
                af.sample_rate = 48000
                af.pts = round(start_s * 48000) + start
                af.time_base = Fraction(1, 48000)
                for packet in astream.encode(af):
                    container.mux(packet)
            for packet in astream.encode():
                container.mux(packet)
    return path


def constant(fps: float, n_frames: int) -> list[float]:
    return [1.0 / fps] * (n_frames - 1)


def texture(height: int, width: int, seed: int = 0) -> np.ndarray:
    """Smooth random texture (trackable corners at every scale, no periodicity)."""
    import cv2

    rng = np.random.default_rng(seed)
    noise = rng.integers(0, 256, (height, width), dtype=np.uint8)
    img = cv2.GaussianBlur(noise, (0, 0), 2.0)
    img = cv2.normalize(img, None, 0, 255, cv2.NORM_MINMAX)
    return np.repeat(img[:, :, None], 3, axis=2)
