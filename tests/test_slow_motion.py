"""Slow-motion clips (elite training videos): video time is converted to real time."""

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from sprintlab.analyze import analyze
from sprintlab.events.synthetic import StartTruth, synthetic_start
from tests.synthetic_video import checkerboard, constant, write_video

CAPTURE, PLAYBACK = 240.0, 30.0
#: Accuracy of the event detector itself (synthetic benchmark at 60 fps: toe-off max |error|
#: 15.1 ms, docs/benchmarks/events-synthetic.md); without the conversion the error would be x8.
DETECTOR_S = 0.02


@pytest.fixture(scope="module")
def slowmo(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    """A block start captured at 240 fps and played at 30 fps (8x slower)."""
    root = tmp_path_factory.mktemp("slowmo")
    seq = synthetic_start(fps=CAPTURE, realistic=True)
    video = write_video(
        root / "slowmo.mp4", constant(PLAYBACK, len(seq)), frame=checkerboard(720, 1280, 16)
    )
    on_video_clock = replace(seq, t=np.arange(len(seq)) / PLAYBACK)  # what pose gives on it
    return video, on_video_clock.to_parquet(root / "slowmo.parquet")


def test_slow_motion_times_are_real_times(slowmo: tuple[Path, Path], tmp_path: Path) -> None:
    video, keypoints = slowmo
    report = analyze(
        video, tmp_path, keypoints=keypoints, time_scale=PLAYBACK / CAPTURE, render=False
    )
    assert report.time_scale == pytest.approx(0.125)
    assert any(r.code == "slow_motion" for r in report.reasons)
    assert report.events is not None
    truth = StartTruth()
    contacts = report.events.contacts
    assert len(contacts) == 4
    for c, (_, td, to) in zip(contacts, truth.contacts, strict=True):
        assert c.touchdown.t == pytest.approx(td, abs=DETECTOR_S)
        assert c.toe_off.t - c.touchdown.t == pytest.approx(to - td, abs=DETECTOR_S)
    by_id = {m.metric_id: m for m in report.metrics}
    contact_1 = by_id["contact_time_1"].value
    assert contact_1 == pytest.approx(truth.contacts[0][2] - truth.contacts[0][1], abs=DETECTOR_S)
    last = (len(report.curves[0].t) - 1) / CAPTURE
    assert report.curves[0].t[-1] == pytest.approx(last, abs=1e-4)


def test_unscaled_slow_motion_loses_the_contacts(slowmo: tuple[Path, Path], tmp_path: Path) -> None:
    """Without the capture rate the motion looks 8x slower: the speed thresholds of the contact
    detector are never reached, so no ground contact is found, why such clips are posture-only."""
    video, keypoints = slowmo
    report = analyze(video, tmp_path, keypoints=keypoints, render=False)
    assert report.events is not None, report.reasons
    assert report.events.contacts == []
    assert "no ground contact found after the block exit" in report.events.warnings
    # The feet are then located by their first movement, and the report says so (ADR 0021).
    assert any("foot-off located by its first movement" in w for w in report.events.warnings)


def test_time_scale_must_be_positive(slowmo: tuple[Path, Path], tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="positive"):
        analyze(slowmo[0], tmp_path, time_scale=0)


def test_keypoints_selected_at_another_time_scale_are_recomputed(
    slowmo: tuple[Path, Path], tmp_path: Path
) -> None:
    # `sprintlab pose` without --time-scale picked the athlete with speeds 8x too slow: reusing that
    # file for a slow-motion analysis must redo the pose (and so the athlete selection).
    from sprintlab.io.keypoints import PoseSequence
    from tests.fakes import FakePoseModel

    video, keypoints = slowmo
    seq = PoseSequence.from_parquet(keypoints)
    stale = replace(seq, meta={**seq.meta, "n_people_max": 1, "selection_time_scale": 1.0})
    path = stale.to_parquet(tmp_path / "stale.parquet")
    model = FakePoseModel()
    report = analyze(
        video,
        tmp_path / "out",
        keypoints=path,
        model=model,
        time_scale=PLAYBACK / CAPTURE,
        render=False,
    )
    assert any(r.code == "stale_keypoints" and "time scale" in r.detail for r in report.reasons)
    assert model.shapes  # the pose model ran
    redone = PoseSequence.from_parquet(tmp_path / "out" / "keypoints.parquet")
    assert redone.meta["selection_time_scale"] == pytest.approx(PLAYBACK / CAPTURE)
