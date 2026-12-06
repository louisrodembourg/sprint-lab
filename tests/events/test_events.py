from pathlib import Path

import numpy as np
import pytest

from sprintlab.events import benchmark
from sprintlab.events.audio import detect_start_signal
from sprintlab.events.detect import (
    EventDetectionError,
    _crossing,
    _ground_line,
    body_height,
    detect_start,
    onset_fit,
)
from sprintlab.events.model import StartEvents
from sprintlab.events.synthetic import H, StartTruth, synthetic_start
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


def test_benchmark_reports_every_event() -> None:
    results = benchmark.run(n_trials=2)
    assert [r.event for r in results] == list(benchmark.EVENTS)
    assert all(r.n > 0 for r in results)
    assert "| touchdown |" in benchmark.to_markdown(results, 60.0)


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


def _walk_in(seq: object, legs: list[tuple[float, float]]) -> tuple[object, float]:
    """Prefix a synthetic start with the athlete arriving: ``legs`` = (duration s, distance in
    body heights, 0 = standing still), ending at the set position. Returns (clip, prefix s)."""
    from dataclasses import replace

    from sprintlab.io.keypoints import PoseSequence

    assert isinstance(seq, PoseSequence)
    fps = 1 / float(np.median(np.diff(seq.t)))
    h = body_height(seq)[0]
    total = sum(d for _, d in legs)
    offsets: list[float] = []
    behind = total
    for duration, distance in legs:
        k = round(duration * fps)
        offsets += list(behind - distance * np.arange(k) / k)
        behind -= distance
    dx = -np.asarray(offsets) * h  # behind the set position, along the running direction (+x)
    pre_xy = seq.xy[0][None] + np.stack([dx, np.zeros_like(dx)], axis=1)[:, None, :]
    pre_box = seq.bbox[0][None] + np.column_stack([dx, 0 * dx, dx, 0 * dx])
    n0 = len(dx)
    clip = replace(
        seq,
        frame=np.arange(n0 + len(seq)),
        t=np.arange(n0 + len(seq)) / fps,
        xy=np.concatenate([pre_xy, seq.xy]),
        conf=np.concatenate([np.repeat(seq.conf[:1], n0, axis=0), seq.conf]),
        bbox=np.concatenate([pre_box, seq.bbox]),
    )
    return clip, n0 / fps


@pytest.mark.parametrize(
    "legs",
    [
        [(0.8, 0.0), (1.0, 0.6)],  # stands still, walks 0.6 h/s to the line
        [(0.8, 0.0), (1.0, 0.6), (0.8, 0.0), (0.6, 0.4)],  # ... with a standing pause on the way
    ],
)
def test_athlete_walking_into_position_is_not_a_start(legs: list[tuple[float, float]]) -> None:
    # Seen on a real clip once the camera was stabilised: the start used to be measured from the
    # clip's first frames, so walking to the line became the "launch" (ADR 0018).
    truth = StartTruth()
    clip, prefix = _walk_in(synthetic_start(truth, seed=3, realistic=True), legs)
    ev = _detect(clip)
    move = ev.get("first_movement")
    assert move is not None
    assert move.t == pytest.approx(prefix + truth.t_move, abs=2.5 * FRAME)
    assert ev.set_window[0] >= prefix - FRAME  # the set is the crouch, not a standing pause
    for c, (_, td, _to) in zip(ev.contacts, truth.contacts, strict=True):
        assert c.touchdown.t == pytest.approx(prefix + td, abs=FRAME)
    assert len(ev.contacts) == 4
