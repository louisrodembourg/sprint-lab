from dataclasses import replace

import numpy as np
import pytest

from sprintlab.geometry.orientation import (
    Side,
    camera_side,
    facing_direction,
    front_leg,
    running_direction,
    to_sagittal,
)
from sprintlab.geometry.sides import fix_swaps
from sprintlab.io.keypoints import PoseSequence
from sprintlab.pose.skeleton import HALPE26, INDEX
from sprintlab.signal.clean import clean_pose

LEG = ("hip", "knee", "ankle", "heel", "big_toe", "small_toe")


def running_athlete(
    n: int = 120, direction: int = 1, fps: float = 60.0, speed: float = 300.0
) -> PoseSequence:
    """Side-view runner with anti-phase legs; x advances along ``direction`` (pixels/s)."""
    t = np.arange(n) / fps
    xy = np.zeros((n, len(HALPE26), 2))
    hip_x = 400 + direction * speed * t
    for name in HALPE26:  # upper body above the hips
        xy[:, INDEX[name], 0] = hip_x
        xy[:, INDEX[name], 1] = 100.0
    for side, phase in (("left", 0.0), ("right", np.pi)):
        a = 0.6 * np.sin(2 * np.pi * 1.8 * t + phase)  # thigh angle from vertical
        b = a - 0.5 * (1 + np.sin(2 * np.pi * 1.8 * t + phase + 1))  # shank angle
        hip = np.stack([hip_x, np.full(n, 200.0)], 1)
        knee = hip + 100 * np.stack([direction * np.sin(a), np.cos(a)], 1)
        ankle = knee + 100 * np.stack([direction * np.sin(b), np.cos(b)], 1)
        fwd = np.stack([np.full(n, direction * 25.0), np.zeros(n)], 1)
        drop = np.array([0.0, 10.0])
        heel = ankle + drop - 0.3 * fwd
        toe = ankle + drop + fwd
        for joint, pos in zip(LEG, (hip, knee, ankle, heel, toe, toe - 0.2 * fwd), strict=True):
            xy[:, INDEX[f"{side}_{joint}"]] = pos
    return PoseSequence(
        frame=np.arange(n, dtype=np.int64),
        t=t,
        xy=xy,
        conf=np.full((n, len(HALPE26)), 0.9),
        bbox=np.tile([0.0, 50.0, 800.0, 450.0], (n, 1)),
        keypoint_names=HALPE26,
    )


def swap_legs(seq: PoseSequence, frames: list[int]) -> PoseSequence:
    xy = seq.xy.copy()
    for j in LEG:
        li, ri = INDEX[f"left_{j}"], INDEX[f"right_{j}"]
        xy[frames, li], xy[frames, ri] = seq.xy[frames, ri], seq.xy[frames, li]
    return replace(seq, xy=xy)


@pytest.mark.parametrize("direction", [1, -1])
def test_direction_camera_side_and_sagittal_frame(direction: int) -> None:
    seq = running_athlete(direction=direction)
    assert facing_direction(seq) == direction
    assert running_direction(seq) == direction
    assert camera_side(direction) is (Side.RIGHT if direction > 0 else Side.LEFT)
    sag = to_sagittal(seq.xy, direction)
    hip = sag[:, INDEX["left_hip"]]
    assert hip[-1, 0] > hip[0, 0]  # always moves forward in the sagittal frame
    assert (sag[:, INDEX["left_knee"], 1] < hip[:, 1]).all()  # knee below hip: Y points up


def test_direction_without_feet_falls_back_to_displacement() -> None:
    seq = running_athlete(direction=-1)
    conf = seq.conf.copy()
    for side in ("left", "right"):
        conf[:, INDEX[f"{side}_heel"]] = 0.1
    assert facing_direction(replace(seq, conf=conf)) is None
    assert running_direction(replace(seq, conf=conf)) == -1


def test_front_leg() -> None:
    seq = running_athlete(direction=-1)
    frames = np.arange(5, dtype=np.int64)
    expected = (
        Side.LEFT
        if -seq.keypoint("left_ankle")[:5, 0].mean() > -seq.keypoint("right_ankle")[:5, 0].mean()
        else Side.RIGHT
    )
    assert front_leg(seq, frames, -1) is expected


def test_clear_label_swaps_are_corrected() -> None:
    truth = running_athlete()
    # Swap frames where the legs are far apart (unambiguous), as a pose model would.
    gap = np.linalg.norm(truth.keypoint("left_ankle") - truth.keypoint("right_ankle"), axis=1)
    clear = [int(i) for i in np.flatnonzero(gap > 80)[::7][:8]]
    fixed, reports = fix_swaps(swap_legs(truth, clear))
    np.testing.assert_allclose(fixed.xy, truth.xy)
    assert {r.limb: r.swapped_frames for r in reports}["leg"] == len(clear)
    assert fixed.meta["side_swaps"]["leg"] == len(clear)


def test_correct_labels_are_left_alone() -> None:
    truth = running_athlete()  # legs cross twice per stride: ambiguous frames must not flip
    fixed, reports = fix_swaps(truth)
    assert all(r.swapped_frames == 0 for r in reports)
    np.testing.assert_allclose(fixed.xy, truth.xy)


def test_clean_pose_end_to_end() -> None:
    truth = running_athlete(n=240)
    rng = np.random.default_rng(0)
    noisy = truth.xy + rng.normal(0, 2.0, truth.xy.shape)
    seq = replace(truth, xy=noisy)
    seq.xy[100:103, INDEX["left_ankle"]] = [700.0, 50.0]  # hallucinated jump
    seq.conf[150:153, INDEX["right_knee"]] = 0.05  # occluded
    cleaned, report = clean_pose(seq)
    assert report.spike_points >= 3
    assert report.low_conf_points == 3
    assert report.filled_points >= 6
    assert 4.0 <= report.cutoff_hz <= 15.0
    ankle = INDEX["left_ankle"]
    err_raw = np.nanmean(np.linalg.norm(seq.xy[:, ankle] - truth.xy[:, ankle], axis=1))
    err_clean = np.nanmean(np.linalg.norm(cleaned.xy[:, ankle] - truth.xy[:, ankle], axis=1))
    assert err_clean < 0.5 * err_raw
    assert cleaned.meta["cleaning"]["cutoff_method"].startswith("residual autocorrelation")


def test_missing_frames_do_not_trigger_false_swaps() -> None:
    # Review finding: prediction ignored skipped frames and flipped correct labels after a gap.
    truth = running_athlete()
    seq = replace(truth, xy=truth.xy.copy())
    seq.xy[40:44, INDEX["left_knee"]] = np.nan  # missing frames for one chain
    seq.xy[40:44, INDEX["left_ankle"]] = np.nan
    seq.xy[40:44, INDEX["left_heel"]] = np.nan
    seq.xy[40:44, INDEX["left_big_toe"]] = np.nan
    _, reports = fix_swaps(seq)
    assert {r.limb: r.swapped_frames for r in reports}["leg"] == 0


def test_clean_pose_confidences() -> None:
    truth = running_athlete()
    seq = replace(truth, conf=truth.conf.copy())
    k = INDEX["right_knee"]
    seq.conf[50:53, k] = 0.05  # occluded -> removed then gap-filled
    seq.conf[49, k], seq.conf[53, k] = 0.6, 0.8
    cleaned, _ = clean_pose(seq)
    np.testing.assert_allclose(cleaned.conf[50:53, k], 0.6)  # weakest bound
    assert (cleaned.conf[np.isnan(cleaned.xy[..., 0])] == 0).all()
