import numpy as np
import pytest

from sprintlab.pose.base import Detection
from sprintlab.pose.tracking import Track, build_tracks, iou, select_athlete
from tests.fakes import detection


def _times(n: int, fps: float = 30.0) -> list[float]:
    return [i / fps for i in range(n)]


def _motion(track: Track, n: int, fps: float = 30.0) -> float:
    return track.limb_motion(np.asarray(_times(n, fps)), 1 / fps)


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
    chosen = select_athlete(per_frame, _times(len(per_frame)), image_size=(800, 480))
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
    chosen = select_athlete(per_frame, times, image_size=(1200, 480))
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
    chosen = select_athlete(per_frame, _times(len(per_frame)), image_size=(2000, 480))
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
    chosen = select_athlete(per_frame, _times(len(per_frame)), image_size=(2000, 480))
    assert all(d is not None and d.bbox[3] - d.bbox[1] < 250 for d in chosen)


def test_truncated_track_is_penalised() -> None:
    # Two equally moving people; one is cut by the left image border on every frame.
    per_frame = [
        [detection(10, 50, 200, phase=0.4 * i), detection(400, 50, 200, phase=0.4 * i)]
        for i in range(20)
    ]
    chosen = select_athlete(per_frame, _times(len(per_frame)), image_size=(800, 400))
    assert all(d is not None and d.center[0] > 300 for d in chosen)


def test_gaps_longer_than_the_tracker_are_stitched() -> None:
    # Athlete undetected for 8 frames (> MAX_GAP_FRAMES), then detected again nearby.
    per_frame: list[list[Detection]] = [
        [] if 10 <= i < 18 else [detection(100 + 2 * i, 50, 200, phase=0.4 * i)] for i in range(30)
    ]
    chosen = select_athlete(per_frame, _times(len(per_frame)))
    assert [i for i, d in enumerate(chosen) if d is None] == list(range(10, 18))


def test_stitching_never_jumps_to_another_person() -> None:
    # The athlete leaves; a smaller spectator then appears at the same place: not the athlete.
    per_frame: list[list[Detection]] = [
        [detection(100 + 2 * i, 50, 200, phase=0.4 * i)] for i in range(15)
    ]
    per_frame += [[] for _ in range(3)]
    per_frame += [[detection(135, 140, 90, phase=0.4 * i)] for i in range(12)]
    chosen = select_athlete(per_frame, _times(len(per_frame)))
    assert all(d is None for d in chosen[15:])


def test_stitching_stops_after_long_absence() -> None:
    per_frame: list[list[Detection]] = [
        [detection(100, 50, 200, phase=0.4 * i)] if i < 10 or i >= 40 else [] for i in range(50)
    ]
    chosen = select_athlete(per_frame, _times(len(per_frame)))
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
    chosen = select_athlete(per_frame, _times(len(per_frame)))
    assert all(d is not None for d in chosen)


def test_empty_input() -> None:
    assert select_athlete([[], []], [0.0, 0.1]) == [None, None]


def _track(dets: list[Detection], frames: list[int] | None = None) -> Track:
    return Track(0, frames if frames is not None else list(range(len(dets))), dets)


def test_left_right_swap_lasting_several_frames_is_not_movement() -> None:
    # A swap enters and leaves within 2 lags (0.2 s) of high speed, under MIN_MOVING_S (0.3 s).
    dets = []
    for i in range(300):
        d = detection(500, 20, 300, conf=0.9)
        if 100 <= i < 100 + 8:  # mirrored keypoints (left/right swapped) for 8 frames
            mirrored = d.keypoints.copy()
            mirrored[:, 0] = 2 * 500 - mirrored[:, 0] + 40
            d = Detection(bbox=d.bbox, keypoints=mirrored, scores=d.scores)
        dets.append(d)
    assert _motion(_track(dets), len(dets)) == 0.0


def test_two_short_gestures_around_a_dropout_are_not_one_movement() -> None:
    # A person shifting steadily (0.8 body heights/s) for 0.2 s, undetected for 4 frames (same IoU
    # track), then shifting 0.2 s more: each piece is shorter than MIN_MOVING_S and the samples
    # spanning the dropout are missing, so they are not joined into one movement.
    def at(i: int) -> Detection:
        return detection(500 + 8 * min(max(i - 50, 0), 16), 20, 300, conf=0.9)

    frames = [i for i in range(120) if not 56 <= i < 60]
    assert _motion(_track([at(i) for i in frames], frames), 120) == 0.0
    # Control: the same shift without the dropout is one movement.
    assert _motion(_track([at(i) for i in range(120)]), 120) > 0.0


def test_athlete_split_by_a_dropout_at_block_exit_is_scored_as_a_chain() -> None:
    # The hold fragment alone shows no movement, the moving fragment alone is short: only the
    # stitched chain beats a taller spectator walking for 1 s during the whole clip.
    n, fps, moving = 486, 30.0, 36
    athlete = _sprint_start(n, moving, fps)
    dropout = range(n - moving - 2, n - moving + 4)  # 6 frames > MAX_GAP_FRAMES
    per_frame: list[list[Detection]] = []
    for i in range(n):
        walk = min(max(0, i - 100), 30) / fps
        spectator = detection(1200 + 180 * walk, 20, 300, phase=4 * walk, conf=0.8)
        per_frame.append([spectator] if i in dropout else [athlete[i], spectator])
    chosen = select_athlete(per_frame, _times(len(per_frame)), image_size=(2400, 480))
    kept = [d for i, d in enumerate(chosen) if i not in dropout]
    assert all(d is not None and d.bbox[3] - d.bbox[1] < 250 for d in kept)


def test_frame_times_must_match_the_frames() -> None:
    per_frame = [[detection(100, 50, 200)] for _ in range(5)]
    with pytest.raises(ValueError, match="frame times"):
        select_athlete(per_frame, [0.0, 0.1])
    with pytest.raises(ValueError, match="do not increase"):
        select_athlete(per_frame, [0.0] * 5)


def test_one_duplicated_pts_keeps_the_real_frame_rate() -> None:
    # 240 fps clip with one duplicated PTS: speeds must stay in real time, not assume 30 fps
    # (which would read the sprint 8x too slow, under the movement threshold).
    n, fps = 4800, 240.0
    athlete = _sprint_start(n, 360, fps)
    crossing = range(int(0.7 * fps), int(1.4 * fps))
    per_frame: list[list[Detection]] = []
    for i in range(n):
        frame = [athlete[i]]
        if i in crossing:
            run = (i - crossing[0]) / fps
            frame.append(detection(300 + 900 * run, 40, 300, phase=18 * run, conf=0.8))
        per_frame.append(frame)
    times = _times(n, fps)
    times[1000] = times[999]
    chosen = select_athlete(per_frame, times, image_size=(1200, 480))
    assert all(d is not None and d.bbox[3] - d.bbox[1] < 250 for d in chosen)


def test_athlete_detected_on_every_other_frame_still_moves() -> None:
    # Motion blur at block exit: the athlete is detected on alternate frames only.
    n, fps, moving = 200, 60.0, 60
    frames = [i for i in range(n) if i < n - moving or i % 2 == 0]
    athlete = _sprint_start(n, moving, fps)
    assert _motion(_track([athlete[i] for i in frames], frames), n, fps) > 2.0
