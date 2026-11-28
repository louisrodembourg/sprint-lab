from pathlib import Path

import numpy as np
import pytest

from sprintlab.quality.video_qc import QCReport, Status, assess_video, downscale, sharpness
from tests.synthetic_video import checkerboard, constant, write_video


def _status(report: object, name: str) -> Status:
    checks = {c.name: c for c in report.checks}  # type: ignore[attr-defined]
    return checks[name].status


def test_sharpness_orders_sharp_above_flat() -> None:
    sharp = checkerboard(360, 640, cell=4)[:, :, 0]
    flat = np.full((360, 640), 128, dtype=np.uint8)
    assert sharpness(sharp) > 100 * max(sharpness(flat), 1e-6)
    assert sharpness(flat) == pytest.approx(0.0)


def test_downscale_is_resolution_independent() -> None:
    img = checkerboard(1080, 1920, cell=24)[:, :, 0]
    small = downscale(img)
    assert small.shape == (360, 640)
    # A board downscaled 3x (cells 24 -> 8 px) is as sharp as a native board with 8 px cells.
    native = checkerboard(360, 640, cell=8)[:, :, 0]
    assert sharpness(img) == pytest.approx(sharpness(native), rel=0.05)


def test_good_video_passes(tmp_path: Path) -> None:
    path = write_video(
        tmp_path / "good.mp4",
        constant(60, 150),
        frame=checkerboard(720, 1280, cell=16, level=200),
        audio=True,
    )
    report = assess_video(path)
    assert report.verdict is Status.OK, [c for c in report.checks if c.status is not Status.OK]


def test_low_fps_warns_and_very_low_fps_fails(tmp_path: Path) -> None:
    warn = assess_video(write_video(tmp_path / "30.mp4", constant(30, 75)))
    assert _status(warn, "fps") is Status.WARN
    fail = assess_video(write_video(tmp_path / "15.mp4", constant(15, 40)))
    assert _status(fail, "fps") is Status.FAIL
    assert fail.verdict is Status.FAIL


def test_short_portrait_dark_blurry_video_is_flagged(tmp_path: Path) -> None:
    dark_flat = np.full((640, 360, 3), 20, dtype=np.uint8)
    report = assess_video(write_video(tmp_path / "bad.mp4", constant(60, 60), frame=dark_flat))
    assert _status(report, "orientation") is Status.WARN
    assert _status(report, "duration") is Status.FAIL  # 1 s < 2 s
    assert _status(report, "brightness") is Status.WARN
    assert _status(report, "sharpness") is Status.WARN
    assert _status(report, "audio") is Status.WARN
    assert report.verdict is Status.FAIL


def test_variable_frame_rate_is_warned(tmp_path: Path) -> None:
    # Irregular intervals (16.7 / 20 ms) below the drop threshold: true variable frame rate.
    intervals = [1 / 60 if i % 3 else 1 / 50 for i in range(150)]
    report = assess_video(write_video(tmp_path / "vfr.mp4", intervals))
    assert _status(report, "fps_jitter") is Status.WARN


def test_single_dropped_frame_keeps_verdict_clean(tmp_path: Path) -> None:
    intervals = [1 / 60] * 149
    intervals[70] = 2 / 60
    report = assess_video(
        write_video(
            tmp_path / "drop.mp4",
            intervals,
            frame=checkerboard(720, 1280, cell=16, level=200),
            audio=True,
        )
    )
    assert _status(report, "fps_jitter") is Status.OK
    assert _status(report, "dropped_frames") is Status.OK
    assert report.verdict is Status.OK


def test_portrait_phone_video_is_warned(tmp_path: Path) -> None:
    report = assess_video(write_video(tmp_path / "p.mp4", constant(60, 150), rotation_deg=90))
    assert _status(report, "orientation") is Status.WARN


def test_verdict_is_serialised() -> None:
    assert "verdict" in QCReport.model_computed_fields
