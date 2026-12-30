from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from sprintlab.events import benchmark
from sprintlab.events.audio import detect_start_signal
from sprintlab.events.detect import (
    EventDetectionError,
    _crossing,
    _foot_off,
    _ground_line,
    body_height,
    detect_start,
    onset_fit,
)
from sprintlab.events.model import StartEvents
from sprintlab.events.synthetic import H, StartTruth, random_truth, synthetic_start
from sprintlab.io.keypoints import PoseSequence
from sprintlab.pose.skeleton import INDEX
from sprintlab.signal.clean import clean_pose
from tests.synthetic_video import constant, write_video

FRAME = 1 / 60


def _detect(raw: object) -> StartEvents:
    filtered, _ = clean_pose(raw, cutoff=15.0)  # type: ignore[arg-type]
    unfiltered, _ = clean_pose(raw, lowpass=False)  # type: ignore[arg-type]
    return detect_start(filtered, unfiltered=unfiltered)


@pytest.mark.parametrize(
    ("direction", "front", "realistic"),
    [(1, "left", False), (1, "right", True), (-1, "left", True), (-1, "right", True)],
)
def test_block_start_events_match_ground_truth(direction: int, front: str, realistic: bool) -> None:
    # realistic: hands/far arm dropping out, heel lift during the push, raised pedals, crouched
    # bounding box (review finding: tests used to only mirror an idealised generator).
    truth = StartTruth()
    ev = _detect(
        synthetic_start(truth, direction=direction, front=front, seed=3, realistic=realistic)
    )
    assert ev.direction == direction
    assert ev.front_leg == front
    assert not ev.warnings
    tol = {
        "first_movement": 2.5 * FRAME,
        "rear_foot_off": 1.5 * FRAME,
        "front_foot_off": 1.5 * FRAME,
    }
    expected = {
        "first_movement": truth.t_move,
        "rear_foot_off": truth.t_rear_off,
        "front_foot_off": truth.t_front_off,
    }
    for name, t in expected.items():
        found = ev.get(name)  # type: ignore[arg-type]
        assert found is not None
        assert found.t == pytest.approx(t, abs=tol[name]), name
    assert ev.set_window[1] <= truth.t_move + tol["first_movement"]

    rear = "right" if front == "left" else "left"
    assert [c.side for c in ev.contacts] == [rear, front, rear, front]
    for c, (_, td, to) in zip(ev.contacts, truth.contacts, strict=True):
        assert c.touchdown.t == pytest.approx(td, abs=FRAME)
        assert c.toe_off.t == pytest.approx(to, abs=FRAME)
        assert c.contact_time == pytest.approx(to - td, abs=1.5 * FRAME)
        assert c.touchdown.step == c.step


@pytest.mark.parametrize("fps", [30.0, 60.0, 240.0])
@pytest.mark.parametrize("drift", [(0.05, 0.0), (-0.04, 0.02), (0.0, 0.05), (0.02, -0.04)])
def test_foot_off_ignores_the_shoe_rolling_on_its_tip(
    fps: float, drift: tuple[float, float]
) -> None:
    # Seen on real 240 fps starts: the toe point drifts while the foot is still on the ground, and
    # its onset was taken for the foot-off (30-90 ms early, first flight 110 ms instead of 23).
    truth = StartTruth()
    ev = _detect(synthetic_start(truth, fps=fps, seed=5, realistic=True, toe_drift=drift))
    rear, front = ev.get("rear_foot_off"), ev.get("front_foot_off")
    assert rear is not None
    assert front is not None
    tol = max(0.5 / fps, 0.010)
    assert rear.t == pytest.approx(truth.t_rear_off, abs=tol)
    assert front.t == pytest.approx(truth.t_front_off, abs=tol)
    assert len(ev.contacts) == 4


def test_foot_off_needs_a_toe_that_was_still() -> None:
    t = np.arange(10) / 60
    assert _foot_off(t, np.full(10, 3.0), 9, 0.0) is None


def test_uncertainties_come_from_the_benchmark() -> None:
    ev = _detect(synthetic_start())
    first = ev.get("first_movement")
    assert first is not None
    assert first.uncertainty_s == pytest.approx(0.020)
    assert all(e.uncertainty_s >= FRAME / 2 - 1e-5 for e in ev.events)  # stored at 5 decimals


@pytest.mark.parametrize("power", [1.0, 2.0])
def test_onset_fit_recovers_onset_with_offset(power: float) -> None:
    t = np.arange(0, 1, FRAME)
    t0 = 0.4321
    d = 3.0 + 50.0 * np.clip(t - t0, 0, None) ** power
    assert onset_fit(t, d, 0.1, 0.8) == pytest.approx(t0, abs=FRAME / 5)


def test_uncertainties_follow_the_frame_rate() -> None:
    ev30 = _detect(synthetic_start(fps=30.0))
    off = ev30.get("front_foot_off")
    assert off is not None
    assert off.uncertainty_s == pytest.approx(0.025)  # 30 fps table, not the 60 fps one


def test_body_height_uses_segments_not_the_crouched_box() -> None:
    seq = synthetic_start(realistic=True)
    h, method = body_height(seq)
    box95 = float(np.nanpercentile(seq.bbox[:, 3] - seq.bbox[:, 1], 95))
    assert method == "segment chain"
    assert abs(h - H) < abs(box95 - H)
    assert h == pytest.approx(H, rel=0.08)


def test_hidden_contact_stops_numbering_with_a_warning() -> None:
    ev = _detect(synthetic_start(realistic=True, hide_contact=2))
    assert len(ev.contacts) == 1
    assert any("step 2 not detected" in w for w in ev.warnings)


def test_slow_airborne_phase_is_not_a_contact() -> None:
    # Foot hovering slowly well above the ground after the clip's last contact (review finding:
    # plain least squares let such a phase define the ground line).
    seq = synthetic_start(realistic=True, duration=2.4)
    k = INDEX["right_big_toe"]
    hover = seq.t > 2.1
    seq.xy[hover, k] = seq.xy[np.flatnonzero(hover)[0], k] + np.array([0.0, -0.25 * H])
    seq.xy[hover, INDEX["right_small_toe"]] = seq.xy[hover, k]
    ev = _detect(seq)
    assert all(c.touchdown.t < 2.1 for c in ev.contacts)


def test_ground_line_is_robust_to_an_airborne_candidate() -> None:
    pts = np.array([[0.0, 0.0], [100.0, 1.0], [200.0, 2.0], [300.0, 60.0], [400.0, 4.0]])
    m, q = _ground_line(pts, tol=10.0)
    assert m == pytest.approx(0.01, abs=1e-6)
    assert q == pytest.approx(0.0, abs=1e-6)
    m2, q2 = _ground_line(pts[:2], tol=10.0)
    assert (m2, q2) == (0.0, 0.0)


def test_crossing_is_never_extrapolated() -> None:
    t = np.array([0.0, 1.0])
    assert _crossing(t, np.array([2.0, 0.0]), 0, 1, 1.0) == pytest.approx(0.5)
    assert _crossing(t, np.array([0.5, 0.2]), 0, 1, 1.0) is None


def test_onset_fit_requires_an_increase() -> None:
    t = np.arange(0, 1, FRAME)
    with pytest.raises(EventDetectionError, match="increasing"):
        onset_fit(t, -np.clip(t - 0.5, 0, None), 0.1, 0.9)


def test_clip_without_start_is_rejected() -> None:
    truth = StartTruth(t_move=5.0, t_rear_off=5.2, t_front_off=5.4)  # never moves in 2.1 s
    with pytest.raises(EventDetectionError, match="never leaves"):
        _detect(synthetic_start(truth))


def test_phase_labels_and_json_round_trip(tmp_path: Path) -> None:
    ev = _detect(synthetic_start())
    assert ev.phase_at(0.3) == "set"
    assert ev.phase_at(0.9) == "block push"
    first = ev.contacts[0]
    assert ev.phase_at((first.touchdown.t + first.toe_off.t) / 2).startswith("step 1 contact")
    back = StartEvents.load(ev.save(tmp_path / "e.json"))
    assert back == ev


def _clap_video(tmp_path: Path, clap_t: float) -> Path:
    rate = 48000
    rng = np.random.default_rng(0)
    audio = rng.normal(0, 0.002, int(2.0 * rate))  # background noise
    i = int(clap_t * rate)
    audio[i : i + 480] += np.hanning(480) * 0.8  # 10 ms clap
    return write_video(tmp_path / "clap.mp4", constant(60, 120), audio=audio)


def test_start_signal_from_clap(tmp_path: Path) -> None:
    video = _clap_video(tmp_path, clap_t=0.50)
    t, warning = detect_start_signal(video, first_movement_t=0.65)
    assert warning is None
    assert t == pytest.approx(0.50, abs=0.005)


def test_start_signal_warnings(tmp_path: Path) -> None:
    silent = write_video(tmp_path / "silent.mp4", constant(60, 120))
    assert detect_start_signal(silent, 0.8) == (None, "no audio track: start signal unavailable")
    video = _clap_video(tmp_path, clap_t=0.20)
    t, warning = detect_start_signal(video, first_movement_t=1.0)  # 800 ms "reaction"
    assert t == pytest.approx(0.20, abs=0.005)
    assert warning is not None
    assert "implausible" in warning


def test_missed_first_contact_never_shifts_the_numbering() -> None:
    # The first stance found is then the front foot's: it used to be numbered step 1.
    seq = synthetic_start(realistic=True, hide_contact=1)
    ev = detect_start(clean_pose(seq, cutoff=15.0)[0], unfiltered=clean_pose(seq, lowpass=False)[0])
    assert ev.contacts == []
    assert any("step 1" in w and "not detected" in w for w in ev.warnings)


def test_benchmark_reports_every_event() -> None:
    results = benchmark.run(n_trials=2)
    assert [r.event for r in results] == list(benchmark.EVENTS)
    assert {r.event: (r.n, r.expected) for r in results} == {
        "first_movement": (2, 2),
        "rear_foot_off": (2, 2),
        "front_foot_off": (2, 2),
        "touchdown": (8, 8),
        "toe_off": (8, 8),
    }
    assert "| touchdown | 8/8 |" in benchmark.to_markdown(results, 60.0)


def test_benchmark_counts_rejected_starts_as_missed(monkeypatch: pytest.MonkeyPatch) -> None:
    def reject(*_: object, **__: object) -> StartEvents:
        raise EventDetectionError("no start")

    monkeypatch.setattr(benchmark, "detect_start", reject)
    results = benchmark.run(n_trials=1)
    assert [(r.n, r.expected) for r in results] == [(0, 1), (0, 1), (0, 1), (0, 4), (0, 4)]
    assert "| toe_off | 0/4 | — |" in benchmark.to_markdown(results, 60.0)


def test_random_starts_differ_and_keep_their_events_in_order() -> None:
    starts = [random_truth(np.random.default_rng(s)) for s in range(20)]
    assert len({s.t_move * 60 % 1 for s in starts}) == 20  # not always the same frame alignment
    for s in starts:
        times = [s.t_move, s.t_rear_off, s.t_front_off, *(t for c in s.contacts for t in c[1:])]
        assert times == sorted(times)


def test_pipeline_adds_the_start_signal_from_the_audio(tmp_path: Path) -> None:
    from sprintlab.events.pipeline import detect_events

    seq = synthetic_start(duration=2.0)  # first movement at 0.60 s
    video = _clap_video(tmp_path, clap_t=0.45)
    result = detect_events(seq, video)
    signal = result.get("start_signal")
    assert signal is not None
    assert signal.t == pytest.approx(0.45, abs=0.005)
    assert [e.t for e in result.events] == sorted(e.t for e in result.events)

    broken = tmp_path / "broken.mp4"
    broken.write_bytes(b"not a video")
    unreadable = detect_events(seq, broken)
    assert unreadable.get("start_signal") is None
    assert any("audio unreadable" in w for w in unreadable.warnings)


def _walk_in(
    legs: list[tuple[float, float]],
    hold: float = StartTruth().t_move,
    scale: float = 1.0,
    jitter_px: float = 1.0,
    jump: int | None = None,
    spike: float | None = None,
) -> tuple[PoseSequence, float]:
    """A synthetic start whose athlete arrives first: ``legs`` = (duration s, forward distance in
    body heights, 0 = standing still), ending at the set position, held ``hold`` s before the
    start. ``scale`` shrinks the image (athlete ``scale`` * 300 px tall) and ``jitter_px`` is the
    keypoint noise added to every frame; ``jump``: prefix frame where the detection jumps 0.35 h
    (another person, a misdetection); ``spike``: time after the clip's t = 0 where every keypoint
    jumps 0.06 h for one frame. Returns (clip, time of the synthetic clip's t = 0)."""
    seq = synthetic_start(StartTruth(), seed=3, realistic=True)
    fps = 1 / float(np.median(np.diff(seq.t)))
    cut = round((StartTruth().t_move - hold) * fps)
    seq = replace(
        seq,
        frame=seq.frame[cut:],
        t=seq.t[cut:],
        xy=seq.xy[cut:],
        conf=seq.conf[cut:],
        bbox=seq.bbox[cut:],
    )
    offsets: list[float] = []
    behind = sum(d for _, d in legs)
    for duration, distance in legs:
        k = round(duration * fps)
        offsets += list(behind - distance * np.linspace(0, 1, k, endpoint=False))
        behind -= distance
    dx = -np.asarray(offsets) * body_height(seq)[0]  # behind the set, along +x
    n0 = len(dx)
    shift = np.stack([dx, np.zeros_like(dx)], axis=1)
    if jump is not None:
        shift[jump, 0] += 0.35 * body_height(seq)[0]
    xy = np.concatenate([seq.xy[0][None] + shift[:, None, :], seq.xy]) * scale
    if spike is not None:
        xy[n0 + round(spike * fps) - cut, :, 0] += 0.06 * body_height(seq)[0] * scale
    rng = np.random.default_rng(7)
    xy = xy + rng.normal(0.0, jitter_px, xy.shape)
    box = np.concatenate([seq.bbox[0][None] + np.column_stack([dx, 0 * dx, dx, 0 * dx]), seq.bbox])
    clip = replace(
        seq,
        frame=np.arange(n0 + len(seq)),
        t=np.arange(n0 + len(seq)) / fps,
        xy=xy,
        conf=np.concatenate([np.repeat(seq.conf[:1], n0, axis=0), seq.conf]),
        bbox=box * scale,
    )
    return clip, n0 / fps - cut / fps


def _assert_start_found(ev: StartEvents, t0: float, set_from: float, frames: float = 2.5) -> None:
    truth = StartTruth()
    move = ev.get("first_movement")
    assert move is not None
    assert move.t == pytest.approx(t0 + truth.t_move, abs=frames * FRAME)
    # The set is the crouch, not a standing pause; the last frames of a slow approach (0.3 h/s:
    # 0.005 h per frame) are within the set's noise band.
    assert ev.set_window[0] >= set_from - 2 * FRAME
    assert len(ev.contacts) == 4
    for c, (_, td, _to) in zip(ev.contacts, truth.contacts, strict=True):
        assert c.touchdown.t == pytest.approx(t0 + td, abs=1.5 * FRAME)


WALK = [(0.8, 0.0), (1.0, 0.6)]  # stands still, walks 0.6 h/s to the line


@pytest.mark.parametrize(
    "legs",
    [
        WALK,
        [*WALK, (0.8, 0.0), (0.6, 0.4)],  # ... with a standing pause on the way
        [(0.8, 0.0), (2.0, 0.6)],  # slow repositioning at 0.3 h/s, as on the real clip
    ],
)
def test_athlete_walking_into_position_is_not_a_start(legs: list[tuple[float, float]]) -> None:
    # Seen on a real clip once the camera was stabilised: the start used to be measured from the
    # clip's first frames, so walking to the line became the "launch" (ADR 0018).
    clip, t0 = _walk_in(legs)
    ev = _detect(clip)
    _assert_start_found(ev, t0, set_from=t0)
    assert not any("searched" in w for w in ev.warnings)


def test_walk_in_found_on_a_small_noisy_athlete() -> None:
    # 150 px tall with 4 px jitter: over 0.1 s the hip jitter reads like walking (review); the old
    # rule found no still set position at all.
    clip, t0 = _walk_in(WALK, scale=0.5, jitter_px=4.0)
    ev = _detect(clip)
    move = ev.get("first_movement")
    assert move is not None
    assert move.t == pytest.approx(t0 + StartTruth().t_move, abs=2.5 * FRAME)
    assert ev.set_window[0] >= t0 - FRAME
    assert len(ev.contacts) >= 3  # contacts at this noise level are another matter


def test_a_detection_jump_is_not_the_sprint() -> None:
    clip, t0 = _walk_in(WALK, jump=20)  # one frame 0.35 h ahead while standing: 21 h/s
    _assert_start_found(_detect(clip), t0, set_from=t0)


def test_a_one_frame_spike_in_the_set_does_not_move_the_search() -> None:
    from sprintlab.events.detect import _settled_region

    clip, t0 = _walk_in(WALK, spike=0.3)  # every keypoint 0.06 h ahead for one frame
    seq, _ = clean_pose(clip, cutoff=15.0)
    hips = np.nanmean(np.stack([seq.keypoint("left_hip"), seq.keypoint("right_hip")]), axis=0)
    region = _settled_region(seq.t, hips, body_height(seq)[0])
    assert region.warning is None
    # Starts once the walk is within 0.10 h of the set (its last ~0.17 s at 0.6 h/s), not after
    # the spike at t0 + 0.3 s.
    assert t0 - 0.3 <= seq.t[region.start] <= t0


@pytest.mark.parametrize("wait", [1.0, 3.0])
def test_waiting_on_one_knee_is_not_the_set(wait: float) -> None:
    # Seen on real 240 fps clips: hips 0.13 h below the set while kneeling, stiller than in the
    # short set that follows. The knee angles were then read 45 degrees off (ADR 0022).
    fps = 60
    clip, t0 = _walk_in([(wait + 0.3, 0.0)], hold=0.4, jitter_px=0.3)
    down = 0.13 * body_height(clip)[0]
    n_wait, n_rise = round(wait * fps), round(0.3 * fps)
    drop = np.r_[np.full(n_wait, down), np.linspace(down, 0.0, n_rise)]
    clip.xy[: drop.size, :, 1] += drop[:, None]
    _assert_start_found(_detect(clip), t0, set_from=t0 + StartTruth().t_move - 0.45)


def test_short_set_hold_after_walking() -> None:
    clip, t0 = _walk_in([(0.8, 0.0), (0.8, 0.7)], hold=0.45)  # 0.875 h/s, then 0.45 s still
    _assert_start_found(_detect(clip), t0, set_from=t0 + StartTruth().t_move - 0.45)


def test_slow_settling_does_not_shift_the_launch_reference() -> None:
    # The hips creep 0.12 h forward at 0.3 h/s (rising from the knee) between walking and the set:
    # the launch is measured from the still set, not from where the athlete knelt.
    clip, t0 = _walk_in([*WALK, (0.4, 0.12)])
    # The end of the creep is within the set's noise band: the set may start a frame earlier.
    _assert_start_found(_detect(clip), t0, set_from=t0 - FRAME)


def test_no_sprint_warns_that_the_whole_clip_was_searched() -> None:
    from sprintlab.events.detect import _settled_region

    t = np.arange(120) / 60.0
    hips = np.zeros((120, 2))
    region = _settled_region(t, hips, h=300.0)
    assert region.start == 0
    assert region.warning is not None
    assert "first frames" in region.warning
