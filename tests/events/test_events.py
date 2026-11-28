from pathlib import Path

import numpy as np
import pytest

from sprintlab.events import benchmark
from sprintlab.events.audio import detect_start_signal
from sprintlab.events.detect import EventDetectionError, detect_start, onset_fit
from sprintlab.events.model import StartEvents
from sprintlab.events.synthetic import StartTruth, synthetic_start
from sprintlab.signal.clean import clean_pose
from tests.synthetic_video import constant, write_video

FRAME = 1 / 60


def _detect(raw: object) -> StartEvents:
    filtered, _ = clean_pose(raw, cutoff=15.0)  # type: ignore[arg-type]
    unfiltered, _ = clean_pose(raw, lowpass=False)  # type: ignore[arg-type]
    return detect_start(filtered, unfiltered=unfiltered)


@pytest.mark.parametrize(("direction", "front"), [(1, "left"), (1, "right"), (-1, "left")])
def test_block_start_events_match_ground_truth(direction: int, front: str) -> None:
    truth = StartTruth()
    ev = _detect(synthetic_start(truth, direction=direction, front=front, seed=3))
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
    assert first.uncertainty_s == pytest.approx(0.026)
    assert all(e.uncertainty_s >= FRAME / 2 - 1e-5 for e in ev.events)  # stored at 5 decimals


@pytest.mark.parametrize("power", [1.0, 2.0])
def test_onset_fit_recovers_onset_with_offset(power: float) -> None:
    t = np.arange(0, 1, FRAME)
    t0 = 0.4321
    d = 3.0 + 50.0 * np.clip(t - t0, 0, None) ** power
    assert onset_fit(t, d, 0.1, 0.8) == pytest.approx(t0, abs=FRAME / 5)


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
