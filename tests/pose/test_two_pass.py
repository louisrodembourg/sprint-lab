"""High-speed clips: a first pass at ~30 fps finds the start, only the start is read in full."""

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

import sprintlab.pose.runner as runner
from sprintlab.events.pipeline import detect_events
from sprintlab.events.synthetic import StartTruth, synthetic_start
from sprintlab.io.keypoints import MEASURED_FRAMES, PoseSequence
from sprintlab.pose.base import Detection, UInt8Array
from sprintlab.pose.skeleton import HALPE26
from tests.fakes import detection
from tests.synthetic_video import constant, write_video

FPS = 240
WAIT_S = 4.0  # the athlete holds still this long before the simulated start


def _long_start() -> PoseSequence:
    start = synthetic_start(StartTruth(), fps=FPS, seed=2, realistic=True)
    wait = round(WAIT_S * FPS)
    index = np.r_[np.arange(wait) % 60, np.arange(len(start))]  # loops the noise of the set
    return replace(
        start,
        frame=np.arange(index.size, dtype=np.int64),
        t=np.arange(index.size) / FPS,
        xy=start.xy[index],
        conf=start.conf[index],
        bbox=start.bbox[index],
    )


class ByFrame:
    """Answers with the known keypoints of the frame whose index is written in the image."""

    name = "by-frame"
    keypoint_names = HALPE26

    def __init__(self, truth: PoseSequence, blind: set[int] | None = None) -> None:
        self.truth, self.blind = truth, blind or set()
        self.calls: list[int] = []

    @property
    def provenance(self) -> dict[str, str]:
        return {"model": self.name}

    def __call__(self, image_bgr: UInt8Array) -> list[Detection]:
        i = int(image_bgr[0, 0, 0]) + 256 * int(image_bgr[0, 0, 1])
        self.calls.append(i)
        bystander = detection(cx=1500, top=100, height=200)
        if i in self.blind:
            return [bystander]
        t = self.truth
        return [bystander, Detection(bbox=t.bbox[i], keypoints=t.xy[i], scores=t.conf[i])]


@pytest.fixture
def clip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, PoseSequence]:
    truth = _long_start()
    n = len(truth)
    video = write_video(tmp_path / "fast.mp4", constant(FPS, n))

    def numbered(
        _path: Path, every: int = 1, start: int = 0, stop: int | None = None
    ) -> Iterator[tuple[int, float, UInt8Array]]:
        for i in range(start, n if stop is None else min(stop, n)):
            if i % every == 0:
                image = np.zeros((2, 2, 3), np.uint8)
                image[0, 0, :2] = i % 256, i // 256
                yield i, i / FPS, image

    monkeypatch.setattr(runner, "iter_bgr_frames", numbered)
    return video, truth


def test_only_the_start_is_read_in_full(clip: tuple[Path, PoseSequence]) -> None:
    video, truth = clip
    model = ByFrame(truth)
    seq = runner.run_pose(video, model)

    first, stop = seq.meta[MEASURED_FRAMES]
    assert len(model.calls) == len(set(model.calls))  # no frame is detected twice
    assert len(model.calls) < 0.6 * len(truth)
    assert set(range(first, stop)) <= set(model.calls)
    assert first <= (WAIT_S + StartTruth().t_move - 0.3) * FPS
    assert stop >= min(len(truth), (WAIT_S + StartTruth().contacts[-1][2] + 0.1) * FPS)
    np.testing.assert_array_equal(seq.xy[first:stop], truth.xy[first:stop])
    assert len(seq) == len(truth)
    assert seq.detected[:first].all()  # joined detections: a smooth skeleton before the start


def test_same_events_as_the_full_reading(clip: tuple[Path, PoseSequence]) -> None:
    video, truth = clip
    fast = detect_events(runner.run_pose(video, ByFrame(truth)).measured())
    full_model = ByFrame(truth)
    full = runner.run_pose(video, full_model, every_frame=True)
    assert MEASURED_FRAMES not in full.meta
    assert sorted(full_model.calls) == list(range(len(truth)))
    slow = detect_events(full)
    for event in slow.events:
        if event.name == "set_start":  # a hold longer than the window is reported shorter
            continue
        same = [e for e in fast.events if (e.name, e.step) == (event.name, event.step)]
        assert same[0].t == pytest.approx(event.t, abs=event.uncertainty_s), event.name


def test_joined_detections_are_never_measured(clip: tuple[Path, PoseSequence]) -> None:
    video, truth = clip
    seq = runner.run_pose(video, ByFrame(truth))
    first, stop = seq.meta[MEASURED_FRAMES]
    measured = seq.measured()
    assert not measured.detected[:first].any()
    assert not measured.detected[stop:].any()
    assert np.isnan(measured.xy[:first]).all()
    np.testing.assert_array_equal(measured.xy[first:stop], seq.xy[first:stop])
    assert seq.detected[:first].any()  # the original is untouched


def test_the_window_survives_storage(clip: tuple[Path, PoseSequence], tmp_path: Path) -> None:
    video, truth = clip
    seq = runner.run_pose(video, ByFrame(truth))
    again = PoseSequence.from_parquet(seq.to_parquet(tmp_path / "k.parquet"))
    np.testing.assert_array_equal(again.measured().detected, seq.measured().detected)


def test_no_start_reads_every_frame(clip: tuple[Path, PoseSequence]) -> None:
    video, truth = clip
    still = replace(truth, xy=np.repeat(truth.xy[:1], len(truth), axis=0))
    model = ByFrame(still)
    seq = runner.run_pose(video, model)
    assert sorted(model.calls) == list(range(len(truth)))
    assert MEASURED_FRAMES not in seq.meta


def test_athlete_lost_by_the_first_pass_only_is_followed(clip: tuple[Path, PoseSequence]) -> None:
    video, truth = clip
    lost = round((WAIT_S + 1.2) * FPS) // 8 * 8  # one frame of the first pass, during the start
    seq = runner.run_pose(video, ByFrame(truth, blind={lost}))
    first, stop = seq.meta[MEASURED_FRAMES]
    assert first < lost < stop
    assert list(np.flatnonzero(~seq.detected[first:stop]) + first) == [lost]


def test_normal_speed_clips_are_read_in_one_pass(tmp_path: Path) -> None:
    from tests.fakes import FakePoseModel

    model = FakePoseModel()
    seq = runner.run_pose(write_video(tmp_path / "v.mp4", constant(60, 30)), model)
    assert len(model.shapes) == 30
    assert MEASURED_FRAMES not in seq.meta


def test_overlay_shows_joined_detections_but_keeps_the_filtered_ones(
    clip: tuple[Path, PoseSequence],
) -> None:
    from sprintlab.analyze import _with_context

    video, truth = clip
    shown = runner.run_pose(video, ByFrame(truth))
    raw = shown.measured()
    filtered = replace(raw, xy=raw.xy + 1.0)
    drawn = _with_context(filtered, raw, shown)
    first, stop = shown.meta[MEASURED_FRAMES]
    np.testing.assert_array_equal(drawn.xy[:first], shown.xy[:first])
    np.testing.assert_array_equal(drawn.xy[first:stop], filtered.xy[first:stop])
    assert _with_context(truth, truth, truth) is truth  # one pass: nothing to add
