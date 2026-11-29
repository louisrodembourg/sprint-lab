from pathlib import Path

import numpy as np
import pytest

from sprintlab.io.video import (
    VideoReadError,
    iter_gray_frames,
    probe_video,
    read_timestamps,
    timing_stats,
)
from tests.synthetic_video import constant, write_video


def test_timing_stats_constant_rate() -> None:
    ts = np.arange(120) / 60.0
    stats = timing_stats(ts)
    assert stats.measured_fps == pytest.approx(60.0)
    assert stats.fps_jitter == pytest.approx(0.0, abs=1e-9)
    assert stats.dropped_frames == 0


def test_timing_stats_counts_dropped_frames() -> None:
    # 60 fps with two gaps: one missing frame, then two missing frames -> 3 dropped.
    ts = np.concatenate([np.arange(10), np.arange(11, 20), np.arange(22, 30)]) / 60.0
    stats = timing_stats(ts)
    assert stats.measured_fps == pytest.approx(60.0)
    assert stats.dropped_frames == 3


@pytest.mark.parametrize("ts", [np.array([0.0]), np.array([0.5, 0.5, 0.5])])
def test_timing_stats_rejects_degenerate_input(ts: np.ndarray) -> None:
    with pytest.raises(ValueError, match=r"frame|timestamps"):
        timing_stats(ts)


def test_probe_constant_60fps(tmp_path: Path) -> None:
    path = write_video(tmp_path / "c.mp4", constant(60, 90))
    probe = probe_video(path)
    assert probe.n_frames == 90
    assert probe.measured_fps == pytest.approx(60.0, rel=1e-3)
    assert probe.fps_jitter < 0.01
    assert probe.dropped_frames == 0
    assert probe.duration_s == pytest.approx(1.5, abs=1e-3)
    assert probe.display_size == (320, 180)
    assert probe.is_landscape
    assert not probe.has_audio


def test_timestamps_follow_variable_frame_rate(tmp_path: Path) -> None:
    # Phones record VFR: the real intervals must survive, not index / nominal fps.
    intervals = [1 / 60, 1 / 60, 2 / 60, 1 / 60, 1 / 30, 1 / 60]
    path = write_video(tmp_path / "vfr.mp4", intervals)
    ts = read_timestamps(path)
    np.testing.assert_allclose(np.diff(ts), intervals, atol=1e-4)
    assert [round(t, 4) for _, t, _ in iter_gray_frames(path)] == [round(t, 4) for t in ts]


def test_timing_stats_single_drop_is_not_jitter() -> None:
    # One missing frame must be reported as a drop, not also as variable frame rate.
    ts = np.delete(np.arange(150), 75) / 60.0
    stats = timing_stats(ts)
    assert stats.dropped_frames == 1
    assert stats.fps_jitter == pytest.approx(0.0, abs=1e-9)


def test_frame_times_are_consistent_and_relative_to_first_frame(tmp_path: Path) -> None:
    # First PTS is not 0 (as in trimmed clips): both readers must share t0 and frame count.
    intervals = [1 / 60] * 20 + [1 / 30] + [1 / 60] * 10
    path = write_video(tmp_path / "offset.mp4", intervals, start_s=1.25)
    ts = read_timestamps(path)
    frames = [(i, t) for i, t, _ in iter_gray_frames(path)]
    assert ts[0] == 0.0
    assert len(frames) == ts.size == len(intervals) + 1
    np.testing.assert_allclose([t for _, t in frames], ts, atol=1e-9)
    assert [i for i, _ in frames] == list(range(ts.size))


def test_rotation_metadata_swaps_display_size(tmp_path: Path) -> None:
    # Phones store portrait videos as landscape pixels + a 90 degree display matrix.
    path = write_video(tmp_path / "rot.mp4", constant(60, 10), rotation_deg=90)
    probe = probe_video(path)
    assert probe.rotation_deg in (90, 270)
    assert probe.display_size == (180, 320)
    assert not probe.is_landscape


@pytest.mark.parametrize("content", [b"not a video at all", b""])
def test_unreadable_files_raise_video_read_error(tmp_path: Path, content: bytes) -> None:
    path = tmp_path / "broken.mp4"
    path.write_bytes(content)
    with pytest.raises(VideoReadError):
        probe_video(path)


def test_single_frame_video_raises_video_read_error(tmp_path: Path) -> None:
    path = write_video(tmp_path / "one.mp4", [])
    with pytest.raises(VideoReadError, match="two frames"):
        probe_video(path)


def test_iter_gray_frames_subsamples(tmp_path: Path) -> None:
    path = write_video(tmp_path / "c.mp4", constant(60, 30))
    frames = list(iter_gray_frames(path, every=10))
    assert [i for i, _, _ in frames] == [0, 10, 20]
    assert frames[0][2].shape == (180, 320)
    assert frames[0][2].dtype == np.uint8
    with pytest.raises(ValueError, match="every"):
        list(iter_gray_frames(path, every=0))


def test_undecodable_first_audio_track_is_skipped() -> None:
    """iPhone clips put a spatial-audio track (no FFmpeg decoder) before the AAC one."""
    from types import SimpleNamespace
    from typing import Any, cast

    from sprintlab.io.video import decodable_audio_index

    def container(*codecs: str | None) -> Any:
        tracks = [SimpleNamespace(codec_context=c) for c in codecs]
        return cast(Any, SimpleNamespace(streams=SimpleNamespace(audio=tracks)))

    assert decodable_audio_index(container(None, "aac")) == 1
    assert decodable_audio_index(container("aac")) == 0
    assert decodable_audio_index(container(None)) is None
    assert decodable_audio_index(container()) is None
