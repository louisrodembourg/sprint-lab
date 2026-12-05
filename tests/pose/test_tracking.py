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


def _sprint_start(n: int, moving: int, fps: float) -> list[Detection]:
    """An athlete still for ``n - moving`` frames, then sprinting (2.7 body heights/s)."""
    out = []
    for i in range(n):
        run = max(0, i - (n - moving)) / fps  # seconds since the start
        out.append(detection(150 + 540 * run, 100, 200, phase=15 * run, conf=0.8))
    return out


@pytest.mark.parametrize(
    ("n", "moving", "fps"),
    [(200, 30, 30.0), (600, 30, 30.0), (200, 15, 30.0), (4800, 360, 240.0)],
)
def test_athlete_holding_the_set_position_beats_a_runner_crossing_briefly(
    n: int, moving: int, fps: float
) -> None:
    # Seen on real footage: the athlete is still for most of the clip (here 5-15 % moving), then
    # starts; a larger runner crosses the image fast for 0.7 s. Any statistic over all frames of
    # the athlete (median, 90th percentile) picked the runner.
    athlete = _sprint_start(n, moving, fps)
    crossing = range(int(0.7 * fps), int(1.4 * fps))
    per_frame: list[list[Detection]] = []
    for i in range(n):
        frame = [athlete[i]]
        if i in crossing:
            run = (i - crossing[0]) / fps
            frame.append(detection(300 + 900 * run, 40, 300, phase=18 * run, conf=0.8))
        per_frame.append(frame)
    times = [i / fps for i in range(n)]
    chosen = select_athlete(per_frame, image_size=(1200, 480), times=times)
    assert all(d is not None and d.bbox[3] - d.bbox[1] < 250 for d in chosen)


def test_athlete_beats_a_larger_spectator_who_walks_for_a_few_seconds() -> None:
    # Spectator 1.5x taller in the image, present all clip, walking 2.7 s (0.6 body heights/s).
    n, fps = 600, 30.0
    athlete = _sprint_start(n, 30, fps)
    per_frame: list[list[Detection]] = []
    for i in range(n):
        walk = min(max(0, i - 100), 80) / fps
        spectator = detection(800 + 180 * walk, 20, 300, phase=4 * walk, conf=0.8)
        per_frame.append([athlete[i], spectator])
    chosen = select_athlete(per_frame, image_size=(2000, 480))
    assert all(d is not None and d.bbox[3] - d.bbox[1] < 250 for d in chosen)


def test_frequent_isolated_keypoint_spikes_are_not_movement() -> None:
    # A static, larger, confident spectator whose keypoints jump on 1 frame in 8 (left/right swaps,
    # bad links): never a continuous movement, so the athlete still wins.
    rng = np.random.default_rng(1)
    n, fps = 600, 30.0
    athlete = _sprint_start(n, 30, fps)
    per_frame: list[list[Detection]] = []
    for i in range(n):
        spectator = detection(800, 20, 300, conf=0.9)
        if i % 8 == 0:
            jump = spectator.keypoints + rng.normal(0, 60, spectator.keypoints.shape)
            spectator = Detection(bbox=spectator.bbox, keypoints=jump, scores=spectator.scores)
        per_frame.append([athlete[i], spectator])
    chosen = select_athlete(per_frame, image_size=(2000, 480))
    assert all(d is not None and d.bbox[3] - d.bbox[1] < 250 for d in chosen)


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


def test_stitching_never_jumps_to_another_person() -> None:
    # The athlete leaves; a smaller spectator then appears at the same place: not the athlete.
    per_frame: list[list[Detection]] = [
        [detection(100 + 2 * i, 50, 200, phase=0.4 * i)] for i in range(15)
    ]
    per_frame += [[] for _ in range(3)]
    per_frame += [[detection(135, 140, 90, phase=0.4 * i)] for i in range(12)]
    chosen = select_athlete(per_frame)
    assert all(d is None for d in chosen[15:])


def test_stitching_stops_after_long_absence() -> None:
    per_frame: list[list[Detection]] = [
        [detection(100, 50, 200, phase=0.4 * i)] if i < 10 or i >= 40 else [] for i in range(50)
    ]
    chosen = select_athlete(per_frame)
    # Two identical segments 30 frames apart: either may be the athlete, never both linked.
    first, second = chosen[:10], chosen[40:]
    assert all(d is None for d in first) != all(d is None for d in second)


def test_fragments_overlapping_by_a_duplicate_box_are_joined() -> None:
    # Seen on real footage: for 2 frames the athlete gets two boxes, the second one jumps ahead
    # and opens a new track that overlaps the old one; both fragments are the same athlete.
    per_frame: list[list[Detection]] = []
    for i in range(40):
        athlete = detection(100 + 2 * i, 50, 200, phase=0.4 * i)
        if i in (20, 21):
            ahead = detection(100 + 2 * i + 50, 55, 210, phase=0.4 * i)
            per_frame.append([athlete, ahead])
        elif i > 21:
            per_frame.append([detection(100 + 2 * i + 50, 55, 210, phase=0.4 * i)])
        else:
            per_frame.append([athlete])
    chosen = select_athlete(per_frame)
    assert all(d is not None for d in chosen)


def test_empty_input() -> None:
    assert select_athlete([[], []]) == [None, None]
