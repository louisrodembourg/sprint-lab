from dataclasses import replace
from pathlib import Path

import cv2
import numpy as np
import pytest

from sprintlab.analyze import analyze
from sprintlab.events.synthetic import StartTruth, synthetic_start
from sprintlab.io.keypoints import PoseSequence
from sprintlab.quality.camera_motion import (
    MAX_DRIFT_H,
    MAX_ROTATION_DEG,
    MAX_SCALE_CHANGE,
    check_camera,
    measure_camera_motion,
)
from sprintlab.quality.stabilisation import register_background, stabilise, unstabilise
from tests.synthetic_video import constant, texture, write_video

W, H = 1280, 720
CENTRE = (W / 2, H / 2)


def camera(i: int, n: int, shift_px: float, rot_deg: float, zoom: float = 0.0) -> np.ndarray:
    """Similarity mapping reference pixels to frame ``i``: a tripod drifting and tilting."""
    u = i / max(n - 1, 1)
    m = cv2.getRotationMatrix2D(CENTRE, rot_deg * np.sin(np.pi * u), 1.0 + zoom * u)
    m[0, 2] += shift_px * u
    m[1, 2] += 0.5 * shift_px * np.sin(2 * np.pi * u)
    return m


def moving_camera_video(
    path: Path, n: int, shift_px: float, rot_deg: float, zoom: float = 0.0, fps: float = 60.0
) -> tuple[Path, list[np.ndarray]]:
    world = texture(H, W, seed=3)
    mats = [camera(i, n, shift_px, rot_deg, zoom) for i in range(n)]
    frames = [
        cv2.warpAffine(world, m, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        for m in mats
    ]
    return write_video(path, constant(fps, n), frames=frames), mats


def on_camera(seq: PoseSequence, mats: list[np.ndarray]) -> PoseSequence:
    """What the pose model sees: the true keypoints carried by the camera motion."""
    xy = np.stack([seq.xy[i] @ m[:, :2].T + m[:, 2] for i, m in enumerate(mats)])
    bbox = seq.bbox.copy()
    for i, m in enumerate(mats):
        lo = np.array([bbox[i, 0], bbox[i, 1]]) @ m[:, :2].T + m[:, 2]
        hi = np.array([bbox[i, 2], bbox[i, 3]]) @ m[:, :2].T + m[:, 2]
        bbox[i] = [*np.minimum(lo, hi), *np.maximum(lo, hi)]
    return replace(seq, xy=xy, bbox=bbox)


def test_known_drift_and_tilt_are_recovered(tmp_path: Path) -> None:
    n = 40
    video, mats = moving_camera_video(tmp_path / "v.mp4", n, shift_px=60.0, rot_deg=1.5)
    bbox = np.tile([500.0, 200.0, 700.0, 600.0], (n, 1))
    path = register_background(video, bbox)
    assert path.ok.all()
    truth = np.stack(mats)
    # Error at the athlete (image centre) and at the far corners, where a rotation error adds up.
    # Measured: < 0.3 px / < 0.6 px (macOS and Linux decode the H.264 frames slightly differently).
    for p, tol in (([640.0, 360.0], 0.5), ([200.0, 150.0], 1.0), ([1100.0, 650.0], 1.0)):
        got = path.matrix[:, :, :2] @ np.array(p) + path.matrix[:, :, 2]
        want = truth[:, :, :2] @ np.array(p) + truth[:, :, 2]
        assert np.abs(got - want).max() < tol, p
    assert (
        np.abs(path.rotation_deg() - np.degrees(np.arctan2(truth[:, 1, 0], truth[:, 0, 0]))).max()
        < 0.05
    )


def test_stabilised_keypoints_are_back_on_their_true_positions(tmp_path: Path) -> None:
    seq = synthetic_start(fps=60.0, duration=0.7)
    n = len(seq)
    video, mats = moving_camera_video(tmp_path / "v.mp4", n, shift_px=50.0, rot_deg=1.0)
    seen = on_camera(seq, mats)
    path = register_background(video, seen.bbox)
    steady = stabilise(seen, path)
    assert np.nanmax(np.abs(steady.xy - seq.xy)) < 0.6
    back = unstabilise(steady, path)
    np.testing.assert_allclose(back.xy, seen.xy, atol=1e-6)


def test_unregistered_frames_become_undetected(tmp_path: Path) -> None:
    n = 10
    flat = [np.full((H, W, 3), 128, dtype=np.uint8) for _ in range(n)]
    video = write_video(tmp_path / "flat.mp4", constant(60, n), frames=flat)
    seq = synthetic_start(fps=60.0, duration=n / 60.0)
    path = register_background(video, seq.bbox)
    assert path.ok.sum() == 1  # the reference only
    steady = stabilise(seq, path)
    assert not steady.detected[1:].any()
    assert (steady.conf[1:] == 0).all()


def test_zoom_is_not_stabilised(tmp_path: Path) -> None:
    n = 30
    video, _ = moving_camera_video(tmp_path / "v.mp4", n, shift_px=60.0, rot_deg=0.0, zoom=0.06)
    bbox = np.tile([500.0, 200.0, 700.0, 600.0], (n, 1))
    motion, _ = measure_camera_motion(video, bbox, np.arange(n) / 60.0, body_height_px=400.0)
    assert motion.moved
    assert motion.scale_change > MAX_SCALE_CHANGE
    assert "scale" in (motion.refusal() or "")


def test_tripod_drift_is_stabilised_and_the_start_found(tmp_path: Path) -> None:
    """End to end: a block start filmed by a drifting, tilting tripod (0.5° and 60 px, far over
    the 0.03 h gate) is analysed after stabilisation, with events as on a fixed camera."""
    seq = synthetic_start(fps=60.0, realistic=True)
    n = len(seq)
    video, mats = moving_camera_video(tmp_path / "v.mp4", n, shift_px=60.0, rot_deg=0.5)
    keypoints = on_camera(seq, mats).to_parquet(tmp_path / "kp.parquet")
    report = analyze(video, tmp_path / "out", keypoints=keypoints, render=False)
    html = (tmp_path / "out/report.html").read_text()
    camera_row = next(line for line in html.splitlines() if "<code>camera_motion</code>" in line)
    assert "avertissement" in camera_row  # corrected: a warning, not a failed check
    assert "échec" not in camera_row
    assert report.camera is not None
    assert report.camera.moved
    assert report.camera.stabilised
    assert any(r.code == "camera_stabilised" for r in report.reasons)
    assert not any(r.code == "camera_moved" for r in report.reasons)
    assert report.events is not None
    truth = StartTruth()
    contacts = report.events.contacts
    assert len(contacts) == 4
    for c, (_, td, _to) in zip(contacts, truth.contacts, strict=True):
        assert c.touchdown.t == pytest.approx(td, abs=0.02)


def test_fixed_camera_is_not_stabilised(tmp_path: Path) -> None:
    seq = synthetic_start(fps=60.0, duration=0.5)
    n = len(seq)
    video, _ = moving_camera_video(tmp_path / "v.mp4", n, shift_px=0.0, rot_deg=0.0)
    motion, _ = measure_camera_motion(video, seq.bbox, seq.t, body_height_px=400.0)
    assert not motion.moved
    assert not motion.stabilised
    assert motion.drift_px < 1.0


def test_tilt_about_the_athlete_is_corrected_although_the_box_barely_moves(tmp_path: Path) -> None:
    # 2° about the image centre, where the athlete stands: the box corners move < 0.03 h, but
    # angles against the horizontal would be 2° off.
    seq = synthetic_start(fps=60.0, duration=0.5)
    n = len(seq)
    video, mats = moving_camera_video(tmp_path / "v.mp4", n, shift_px=0.0, rot_deg=2.0)
    box = np.tile([CENTRE[0] - 100, CENTRE[1] - 200, CENTRE[0] + 100, CENTRE[1] + 200], (n, 1))
    seen = replace(on_camera(seq, mats), bbox=box)
    camera = check_camera(video, seen, body_height_px=400.0)
    assert camera.motion.drift_h < MAX_DRIFT_H
    assert camera.motion.rotation_deg > MAX_ROTATION_DEG
    assert camera.motion.moved
    assert camera.steady is not None


def test_frames_that_fail_to_register_are_not_a_fixed_camera(tmp_path: Path) -> None:
    # A textured, fixed background for 20 frames, then 10 frames that cannot be registered (a
    # bump, a pan away): the registered frames alone look fixed, the clip is not.
    n = 30
    world = texture(H, W, seed=3)
    frames = [world if i < 20 else np.full((H, W, 3), 128, dtype=np.uint8) for i in range(n)]
    video = write_video(tmp_path / "v.mp4", constant(60, n), frames=frames)
    box = np.tile([500.0, 200.0, 700.0, 600.0], (n, 1))
    motion, _ = measure_camera_motion(video, box, np.arange(n) / 60.0, body_height_px=400.0)
    assert motion.drift_h < MAX_DRIFT_H
    assert motion.verified
    assert motion.moved
    assert "registered" in (motion.refusal() or "")
