import numpy as np
import pytest

from sprintlab.pose.base import Detection
from sprintlab.pose.tracking import build_tracks, iou, select_athlete
from tests.fakes import detection


def test_iou() -> None:
    a = np.array([0.0, 0, 10, 10])
    assert iou(a, a) == pytest.approx(1.0)
    assert iou(a, np.array([5.0, 0, 15, 10])) == pytest.approx(50 / 150)
    assert iou(a, np.array([20.0, 20, 30, 30])) == 0.0


def test_tracks_link_overlapping_boxes_and_split_distant_ones() -> None:
    per_frame = [[detection(100 + 3 * i, 50, 200), detection(600, 50, 200)] for i in range(10)]
    tracks = build_tracks(per_frame)
    assert sorted(len(t.frames) for t in tracks) == [10, 10]


def test_moving_athlete_beats_larger_static_person() -> None:
    # Coach: bigger and static, with low-confidence jittering keypoints (hallucinated limbs).
    rng = np.random.default_rng(0)
    per_frame: list[list[Detection]] = []
    for i in range(30):
        coach = detection(500, 20, 400, phase=0.0, conf=0.3)
        jitter = coach.keypoints + rng.normal(0, 25, coach.keypoints.shape)
        coach = Detection(bbox=coach.bbox, keypoints=jitter, scores=coach.scores)
        athlete = detection(150, 100, 250, phase=0.5 * i, conf=0.8)
        per_frame.append([coach, athlete])
    chosen = select_athlete(per_frame, image_size=(800, 480))
    assert all(d is not None and d.center[0] < 300 for d in chosen)


def test_truncated_track_is_penalised() -> None:
    # Two equally moving people; one is cut by the left image border on every frame.
    per_frame = [
        [detection(10, 50, 200, phase=0.4 * i), detection(400, 50, 200, phase=0.4 * i)]
        for i in range(20)
    ]
    chosen = select_athlete(per_frame, image_size=(800, 400))
    assert all(d is not None and d.center[0] > 300 for d in chosen)


def test_gaps_longer_than_the_tracker_are_stitched() -> None:
    # Athlete undetected for 8 frames (> MAX_GAP_FRAMES), then detected again nearby.
    per_frame: list[list[Detection]] = [
        [] if 10 <= i < 18 else [detection(100 + 2 * i, 50, 200, phase=0.4 * i)] for i in range(30)
    ]
    chosen = select_athlete(per_frame)
    assert [i for i, d in enumerate(chosen) if d is None] == list(range(10, 18))


def test_empty_input() -> None:
    assert select_athlete([[], []]) == [None, None]
