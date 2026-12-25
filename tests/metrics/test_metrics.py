"""Metrics are checked on poses built by forward kinematics from known angles (not on the event
generator, which would be circular), plus end-to-end timing against synthetic ground truth."""

from pathlib import Path

import numpy as np
import pytest

from sprintlab.events.detect import detect_start
from sprintlab.events.model import Contact, Event, StartEvents
from sprintlab.events.synthetic import StartTruth, synthetic_start
from sprintlab.io.keypoints import PoseSequence
from sprintlab.metrics.core import REGISTRY, MetricContext, compute_all
from sprintlab.metrics.docs import render_all
from sprintlab.metrics.kinematics import joint_angle, point_at, segment_angle, wrap_deg
from sprintlab.metrics.pipeline import compute_metrics
from sprintlab.norms import load_norms
from sprintlab.pose.skeleton import HALPE26, INDEX
from sprintlab.signal.clean import clean_pose

THIGH, SHANK, TRUNK = 80.0, 80.0, 100.0


def _unit(deg: float, direction: int) -> np.ndarray:
    """Image-space unit vector of a sagittal angle (anticlockwise from forward, Y up)."""
    r = np.radians(deg)
    return np.array([direction * np.cos(r), -np.sin(r)])


def pose(
    direction: int,
    trunk: float,
    thighs: dict[str, float],
    shanks: dict[str, float],
    hip: tuple[float, float] = (400.0, 200.0),
) -> np.ndarray:
    """(26, 2) image keypoints from segment angles (distal→proximal convention)."""
    xy = np.zeros((len(HALPE26), 2))
    h = np.array(hip)
    sh = h + TRUNK * _unit(trunk, direction)
    for name in HALPE26:
        xy[INDEX[name]] = sh
    for side in ("left", "right"):
        knee = h - THIGH * _unit(thighs[side], direction)  # thigh vector knee→hip
        ankle = knee - SHANK * _unit(shanks[side], direction)  # shank vector ankle→knee
        xy[INDEX[f"{side}_hip"]] = h
        xy[INDEX[f"{side}_shoulder"]] = sh
        xy[INDEX[f"{side}_knee"]] = knee
        xy[INDEX[f"{side}_ankle"]] = ankle
        for part in ("heel", "big_toe", "small_toe"):
            xy[INDEX[f"{side}_{part}"]] = ankle
    return xy


def sequence(frames: list[np.ndarray], fps: float = 60.0) -> PoseSequence:
    n = len(frames)
    return PoseSequence(
        frame=np.arange(n, dtype=np.int64),
        t=np.arange(n) / fps,
        xy=np.stack(frames),
        conf=np.full((n, len(HALPE26)), 0.9),
        bbox=np.tile([0.0, 0.0, 800.0, 450.0], (n, 1)),
        keypoint_names=HALPE26,
    )


def _ev(name: str, t: float, side: str | None = None, step: int | None = None) -> Event:
    return Event(name=name, t=t, frame=round(t * 60), uncertainty_s=0.01, side=side, step=step)  # type: ignore[arg-type]


def events(direction: int, front: str = "left") -> StartEvents:
    stance = "right" if front == "left" else "left"
    td, to = _ev("touchdown", 1.0, stance, 1), _ev("toe_off", 1.2, stance, 1)
    return StartEvents(
        fps=60.0,
        direction=direction,
        front_leg=front,  # type: ignore[arg-type]
        body_height_px=300.0,
        set_window=(0.0, 0.5),
        events=[
            _ev("start_signal", 0.35),
            _ev("first_movement", 0.5),
            _ev("rear_foot_off", 0.68),
            _ev("front_foot_off", 0.85),
            td,
            to,
        ],
        contacts=[Contact(step=1, side=stance, touchdown=td, toe_off=to)],  # type: ignore[arg-type]
    )


def test_angle_conventions() -> None:
    o = np.zeros(2)
    assert segment_angle(o, np.array([1.0, 1.0])) == pytest.approx(45)  # forward-up
    assert segment_angle(o, np.array([1.0, -0.364])) == pytest.approx(-20, abs=0.1)  # forward-down
    assert joint_angle(np.array([0.0, 1.0]), o, np.array([1.0, 0.0])) == pytest.approx(90)
    assert joint_angle(np.array([0.0, 1.0]), o, np.array([0.0, -1.0])) == pytest.approx(180)
    assert wrap_deg(190) == pytest.approx(-170)
    assert wrap_deg(-190) == pytest.approx(170)


def test_point_at_interpolates_between_frames() -> None:
    a = pose(1, 0, {"left": 90, "right": 90}, {"left": 90, "right": 90}, hip=(100, 200))
    b = pose(1, 0, {"left": 90, "right": 90}, {"left": 90, "right": 90}, hip=(110, 200))
    seq = sequence([a, b])
    p = point_at(seq, "left_hip", 0.5 / 60, direction=1)
    assert p[0] == pytest.approx(105)
    assert point_at(seq, "left_hip", 0.5 / 60, direction=-1)[0] == pytest.approx(-105)
    with pytest.raises(ValueError, match="not available"):
        point_at(seq, "left_hip", 1.0, 1)


@pytest.mark.parametrize("direction", [1, -1])
def test_set_position_metrics_recover_known_angles(direction: int) -> None:
    # Front (left) leg: thigh 118°, shank 31° (Bezodis 2019 means); rear: thigh 82°, shank 22°.
    thighs, shanks = {"left": 118.0, "right": 82.0}, {"left": 31.0, "right": 22.0}
    frame = pose(direction, -19.0, thighs, shanks)
    seq = sequence([frame] * 90)
    values = {v.metric_id: v for v in compute_all(MetricContext(seq, events(direction), 1.0))}
    assert values["set_trunk_angle"].value == pytest.approx(-19.0, abs=0.1)
    assert values["set_front_shank_angle"].value == pytest.approx(31.0, abs=0.1)
    assert values["set_rear_shank_angle"].value == pytest.approx(22.0, abs=0.1)
    # Knee included angle = 180 - (thigh - shank) for this planar chain.
    assert values["set_front_knee_angle"].value == pytest.approx(180 - (118 - 31), abs=0.1)
    assert values["set_rear_knee_angle"].value == pytest.approx(180 - (82 - 22), abs=0.1)
    # Hip included angle between trunk (-19°) and thigh pointing hip→knee (thigh + 180°).
    assert values["set_front_hip_angle"].value == pytest.approx(180 - (118 - (-19)), abs=0.1)
    # Published rear hip 80 ± 9 from rear thigh 82° and trunk -19°: 180 - (82 + 19) = 79.
    assert values["set_rear_hip_angle"].value == pytest.approx(79, abs=0.1)
    assert values["set_front_knee_angle"].side == "left"


@pytest.mark.parametrize("direction", [1, -1])
def test_first_stance_metrics_and_published_thigh_separation_sign(direction: int) -> None:
    # Toe-off of the right (contact) leg: contact thigh 60°, swing thigh 162° -> separation +102°
    # like the elite mean (Walker 2021); trunk 43°, contact shank 26°.
    still = pose(direction, -19, {"left": 118, "right": 82}, {"left": 31, "right": 22})
    toe_off = pose(direction, 43, {"left": 162, "right": 60}, {"left": 100, "right": 26})
    touchdown = pose(direction, 39, {"left": 50, "right": 130}, {"left": 20, "right": 35})
    frames = [still] * 55 + [touchdown] * 12 + [toe_off] * 20
    seq = sequence(frames)
    ev = events(direction)
    ev.contacts[0] = ev.contacts[0].model_copy(
        update={
            "touchdown": _ev("touchdown", 60 / 60, "right", 1),
            "toe_off": _ev("toe_off", 75 / 60, "right", 1),
        }
    )
    values = {v.metric_id: v for v in compute_all(MetricContext(seq, ev, 1.0))}
    assert values["gc1_thigh_separation_to"].value == pytest.approx(102, abs=0.1)
    assert values["gc1_trunk_angle_to"].value == pytest.approx(43, abs=0.1)
    assert values["gc1_shank_angle_to"].value == pytest.approx(26, abs=0.1)
    assert values["gc1_thigh_separation_td"].value == pytest.approx(50 - 130, abs=0.1)
    assert values["gc1_shank_angle_td"].side == "right"


def test_timing_metrics_from_events() -> None:
    seq = sequence([pose(1, -19, {"left": 118, "right": 82}, {"left": 31, "right": 22})] * 90)
    values = {v.metric_id: v for v in compute_all(MetricContext(seq, events(1), 1.0))}
    assert values["reaction_time"].value == pytest.approx(0.15)
    assert values["double_leg_push_time"].value == pytest.approx(0.18)
    assert values["single_leg_push_time"].value == pytest.approx(0.17)
    assert values["block_time"].value == pytest.approx(0.35)
    assert values["flight_time_1"].value == pytest.approx(0.15)
    assert values["contact_time_1"].value == pytest.approx(0.2)
    assert values["contact_time_1"].uncertainty == pytest.approx(np.hypot(0.01, 0.01), abs=1e-4)
    assert values["reaction_time"].confidence <= 0.5  # hand clap
    assert values["contact_time_2"].value is None
    assert "step 2" in values["contact_time_2"].note


def test_contact_and_flight_times_below_50_fps_are_never_advised() -> None:
    from dataclasses import replace

    from sprintlab.advice import MIN_CONFIDENCE
    from sprintlab.metrics.start import LOW_FPS_CONFIDENCE

    seq = sequence([pose(1, -19, {"left": 118, "right": 82}, {"left": 31, "right": 22})] * 90)
    at60 = {v.metric_id: v for v in compute_all(MetricContext(seq, events(1), 1.0))}
    slow = events(1).model_copy(update={"fps": 30.0})
    at30 = {
        v.metric_id: v
        for v in compute_all(replace(MetricContext(seq, events(1), 1.0), events=slow))
    }
    for metric_id in ("contact_time_1", "flight_time_1"):
        assert at30[metric_id].value == at60[metric_id].value  # still measured and shown
        assert at30[metric_id].confidence == LOW_FPS_CONFIDENCE < MIN_CONFIDENCE
        assert "30 fps" in at30[metric_id].note
        assert at60[metric_id].confidence > MIN_CONFIDENCE
    assert at30["single_leg_push_time"].confidence == at60["single_leg_push_time"].confidence


def test_end_to_end_timing_matches_synthetic_truth() -> None:
    truth = StartTruth()
    raw = synthetic_start(truth, realistic=True, seed=2)
    ev = detect_start(clean_pose(raw, cutoff=15.0)[0], unfiltered=clean_pose(raw, lowpass=False)[0])
    values, noise = compute_metrics(raw, ev)
    v = {x.metric_id: x for x in values}
    assert 0 < noise < 3
    assert v["block_time"].value == pytest.approx(truth.t_front_off - truth.t_move, abs=0.04)
    for k, (_, td, to) in enumerate(truth.contacts, start=1):
        assert v[f"contact_time_{k}"].value == pytest.approx(to - td, abs=0.025)


def test_every_norm_targets_a_registered_metric_with_the_same_unit() -> None:
    norms = load_norms()
    unit_map = {"deg": "deg", "s": "s", "m": "m", "ratio": "ratio"}
    for metric_id, ns in norms.items():
        assert metric_id in REGISTRY, metric_id
        for n in ns:
            assert unit_map[n.unit] == REGISTRY[metric_id].unit, n.norm_id


def test_metric_docs_are_up_to_date() -> None:
    docs = Path(__file__).parents[2] / "docs" / "metrics"
    for name, content in render_all().items():
        assert (docs / name).read_text(encoding="utf-8") == content, (
            f"{name} is stale: run `uv run sprintlab docs-metrics`"
        )


def test_missing_frames_do_not_drop_set_metrics() -> None:
    # Review finding: one NaN frame at the window centre made the whole metric None.
    frame = pose(1, -19.0, {"left": 118.0, "right": 82.0}, {"left": 31.0, "right": 22.0})
    seq = sequence([frame] * 90)
    seq.xy[10:25, INDEX["right_ankle"]] = np.nan  # far-side ankle occluded (incl. window centre)
    values = {v.metric_id: v for v in compute_all(MetricContext(seq, events(1), 1.0))}
    assert values["set_rear_knee_angle"].value == pytest.approx(120, abs=0.1)
    assert values["set_rear_shank_angle"].value == pytest.approx(22, abs=0.1)
    # 30 set frames, 15 masked: all 15 others are used, including frame 25 right after the gap,
    # which sits exactly on a frame time (review finding: such frames were dropped).
    assert values["set_rear_knee_angle"].note == "median over 15 frames of the set position"


def test_first_stance_uncertainty_includes_event_timing() -> None:
    # Thigh separation rotating at ~1200 deg/s around toe-off: a ±12 ms event uncertainty must
    # dominate the keypoint-noise term (review finding: it used to be ignored).
    frames = []
    for i in range(90):
        swing = 100 + 20 * (i - 75) / 1.0  # +20 deg per frame on the swing thigh
        frames.append(pose(1, 43, {"left": swing, "right": 60}, {"left": 100, "right": 26}))
    seq = sequence(frames)
    ev = events(1)
    toe_off = Event(name="toe_off", t=75 / 60, frame=75, uncertainty_s=0.012, side="right", step=1)
    ev.contacts[0] = ev.contacts[0].model_copy(update={"toe_off": toe_off})
    values = {v.metric_id: v for v in compute_all(MetricContext(seq, ev, 1.0))}
    sep = values["gc1_thigh_separation_to"]
    assert sep.uncertainty is not None
    assert sep.uncertainty == pytest.approx(1200 * 0.012, rel=0.1)
    assert sep.confidence <= 0.7
    assert "event timing" in sep.note


def test_hip_confidence_includes_the_shoulders() -> None:
    frame = pose(1, -19.0, {"left": 118.0, "right": 82.0}, {"left": 31.0, "right": 22.0})
    seq = sequence([frame] * 90)
    for k in ("left_shoulder", "right_shoulder"):
        seq.conf[:, INDEX[k]] = 0.1
    values = {v.metric_id: v for v in compute_all(MetricContext(seq, events(1), 1.0))}
    assert values["set_front_hip_angle"].confidence < values["set_front_knee_angle"].confidence


def test_norm_assessment_is_oriented() -> None:
    norms = load_norms()
    trunk = norms["gc1_trunk_angle_to"][0]  # better: lower (r = -0.59)
    assert trunk.assess(46.0) == pytest.approx((-1.0, "worse"))
    assert trunk.assess(40.0)[1] == "better"
    sep = norms["gc1_thigh_separation_to"][0]  # better: higher
    assert sep.assess(95.0) == pytest.approx((-1.0, "worse"))
    knee = norms["set_front_knee_angle"][0]  # descriptive target
    assert knee.assess(103.0) == pytest.approx((2.0, "off target"))
    assert knee.assess(95.0)[1] == "within"
