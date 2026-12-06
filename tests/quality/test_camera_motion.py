from pathlib import Path

import numpy as np
import pytest

from sprintlab.quality.camera_motion import MAX_DRIFT_H, measure_camera_motion
from tests.synthetic_video import constant, texture, write_video

H, W, N = 360, 640, 60
BODY_H = 200.0  # px: drift thresholds are in body heights
TIMES = np.arange(N) / 60.0


def clip(
    tmp_path: Path, pan_px: float, athlete_speed: float = 6.0, athlete_w: int = 120
) -> tuple[Path, np.ndarray]:
    """Textured background panned by ``pan_px`` per frame + a textured "athlete" box running."""
    world = texture(H, W + int(abs(pan_px) * N) + 2, seed=1)
    athlete = texture(240, athlete_w, seed=2)
    frames, boxes = [], []
    for k in range(N):
        x = round(k * pan_px)
        img = world[:, x : x + W].copy()
        ax = int(20 + athlete_speed * k)
        img[100:340, ax : ax + athlete_w] = athlete
        frames.append(img)
        boxes.append([ax, 100, ax + athlete_w, 340])
    video = write_video(tmp_path / "v.mp4", constant(60, N), frames=frames)
    return video, np.asarray(boxes, dtype=np.float64)


def test_fixed_camera_with_a_running_athlete_is_still(tmp_path: Path) -> None:
    video, boxes = clip(tmp_path, pan_px=0.0)
    m = measure_camera_motion(video, boxes, TIMES, BODY_H)[0]
    assert m.verified
    assert not m.moved
    assert m.drift_px < 2.0  # the athlete moved 354 px but is masked out


def test_masking_matters_when_the_athlete_fills_the_frame(tmp_path: Path) -> None:
    """Filmed from 2-3 m, the athlete holds most corners: unmasked, the median follows them."""
    video, boxes = clip(tmp_path, pan_px=0.0, athlete_speed=3.0, athlete_w=420)
    assert not measure_camera_motion(video, boxes, TIMES, BODY_H)[0].moved
    elsewhere = np.tile([600.0, 0.0, 630.0, 30.0], (N, 1))
    assert measure_camera_motion(video, elsewhere, TIMES, BODY_H)[0].moved


def test_panning_camera_is_detected_and_measured(tmp_path: Path) -> None:
    video, boxes = clip(tmp_path, pan_px=3.0)
    m = measure_camera_motion(video, boxes, TIMES, BODY_H)[0]
    assert m.verified
    assert m.moved
    assert m.drift_px == pytest.approx(3.0 * (N - 1), rel=0.05)
    assert m.drift_h > MAX_DRIFT_H
    assert "body heights" in m.describe()


def test_slow_drift_below_the_threshold_is_tolerated(tmp_path: Path) -> None:
    video, boxes = clip(tmp_path, pan_px=0.05)  # 3 px over the clip = 0.015 h
    m = measure_camera_motion(video, boxes, TIMES, BODY_H)[0]
    assert not m.moved


def test_featureless_background_is_unverified(tmp_path: Path) -> None:
    flat = [np.full((H, W, 3), 128, dtype=np.uint8) for _ in range(N)]
    video = write_video(tmp_path / "flat.mp4", constant(60, N), frames=flat)
    boxes = np.tile([100.0, 100.0, 200.0, 300.0], (N, 1))
    m = measure_camera_motion(video, boxes, TIMES, BODY_H)[0]
    assert not m.verified
    assert not m.moved


def test_athlete_never_detected_is_an_error(tmp_path: Path) -> None:
    video, boxes = clip(tmp_path, pan_px=0.0)
    with pytest.raises(ValueError, match="fewer than 2"):
        measure_camera_motion(video, np.full_like(boxes, np.nan), TIMES, BODY_H)
