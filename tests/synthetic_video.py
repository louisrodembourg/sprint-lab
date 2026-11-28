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
    audio: bool = False,
) -> Path:
    """Write an H.264 video whose frame k is shown at ``sum(intervals_s[:k])`` seconds.

    ``len(intervals_s) + 1`` frames are written. ``frame`` (H x W x 3, uint8) is the image content;
    by default a sharp checkerboard.
    """
    img = checkerboard(height, width, cell=8) if frame is None else frame
    ticks = [0]
    for dt in intervals_s:
        ticks.append(ticks[-1] + round(dt / TIME_BASE))
    with av.open(str(path), "w") as container:
        stream = container.add_stream("libx264", rate=60)
        stream.width, stream.height, stream.pix_fmt = img.shape[1], img.shape[0], "yuv420p"
        stream.time_base = TIME_BASE
        astream = container.add_stream("aac", rate=48000) if audio else None
        for pts in ticks:
            vf = av.VideoFrame.from_ndarray(img, format="rgb24")
            vf.pts, vf.time_base = pts, TIME_BASE
            for packet in stream.encode(vf):
                container.mux(packet)
        for packet in stream.encode():
            container.mux(packet)
        if astream is not None:
            duration = float(ticks[-1] * TIME_BASE)
            samples = np.zeros((1, int(48000 * duration)), dtype=np.float32)
            af = av.AudioFrame.from_ndarray(samples, format="fltp", layout="mono")
            af.sample_rate = 48000
            for packet in astream.encode(af):
                container.mux(packet)
            for packet in astream.encode():
                container.mux(packet)
    return path


def constant(fps: float, n_frames: int) -> list[float]:
    return [1.0 / fps] * (n_frames - 1)
