"""Block-start metrics: set position, block phase timing, steps 1-4, first-stance kinematics.

Definitions follow the reference studies used for the norms (Bezodis et al. 2019; Walker et al.
2021, see norms/*.yaml and kinematics.py for the angle conventions). Every function returns a
``MetricValue`` with an uncertainty and a 0-1 confidence; see docs/metrics for the generated pages.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np

from sprintlab.events.model import Event, EventName
from sprintlab.geometry.orientation import Side
from sprintlab.metrics.core import MetricContext, MetricValue, Phase, metric
from sprintlab.metrics.kinematics import (
    FloatArray,
    angle_uncertainty,
    joint_angle,
    point_at,
    segment_angle,
    wrap_deg,
)

#: Confidence of timing metrics when events were detected without warnings / with warnings.
TIME_CONFIDENCE = (0.85, 0.5)
#: Below this frame rate a ground contact or flight (~0.1 s) spans only a few frames: the value is
#: shown and compared, with ``LOW_FPS_CONFIDENCE``, below the advice threshold (ADR 0019).
MIN_TIMING_FPS = 50.0
LOW_FPS_CONFIDENCE = 0.25


# --- helpers --------------------------------------------------------------------------------


def _event(ctx: MetricContext, name: EventName) -> Event:
    e = ctx.events.get(name)
    if e is None:
        raise ValueError(f"event {name} not detected")
    return e


def _legs(ctx: MetricContext) -> tuple[Side, Side]:
    front = Side(ctx.events.front_leg)
    return front, front.other


def _set_times(ctx: MetricContext) -> np.ndarray:
    start = ctx.events.set_window[0]
    end = _event(ctx, "first_movement").t
    times = ctx.seq.t[(ctx.seq.t >= start) & (ctx.seq.t < end)]
    if times.size < 3:
        raise ValueError("set position too short to measure")
    return times


_MID = {
    "mid_hip": ("left_hip", "right_hip"),
    "mid_shoulder": ("left_shoulder", "right_shoulder"),
}


def _expand(keypoints: tuple[str, ...]) -> tuple[str, ...]:
    """Replace virtual mid points by the keypoints that define them."""
    return tuple(k2 for k in keypoints for k2 in _MID.get(k, (k,)))


def _confidence(ctx: MetricContext, keypoints: tuple[str, ...], times: np.ndarray) -> float:
    names = ctx.seq.keypoint_names
    idx = [names.index(k) for k in _expand(keypoints) if k in names]
    rows = np.searchsorted(ctx.seq.t, times).clip(0, len(ctx.seq) - 1)
    conf = ctx.seq.conf[np.ix_(rows, idx)]
    return float(np.clip(np.nanmean(conf), 0.0, 1.0)) if conf.size else 0.0


def _series(
    ctx: MetricContext, times: np.ndarray, fn: Callable[[float], float]
) -> tuple[float, np.ndarray]:
    """Median of ``fn`` over the frames where it can be computed, and those frame times."""
    values, used = [], []
    for t in times:
        try:
            values.append(fn(float(t)))
            used.append(float(t))
        except ValueError:
            continue
    if not values:
        raise ValueError("keypoints missing during the whole set position")
    return float(np.median(values)), np.array(used)


def _seg_len(ctx: MetricContext, a: str, b: str, t: float) -> float:
    d = ctx.events.direction
    return float(np.linalg.norm(point_at(ctx.seq, a, t, d) - point_at(ctx.seq, b, t, d)))


def _median_len(ctx: MetricContext, a: str, b: str, times: np.ndarray) -> float:
    """Median segment length over frames (robust to frames where a keypoint is missing)."""
    lengths = []
    for t in times:
        try:
            lengths.append(_seg_len(ctx, a, b, float(t)))
        except ValueError:
            continue
    if not lengths:
        raise ValueError(f"segment {a}-{b} never visible")
    return float(np.median(lengths))


# --- set position ---------------------------------------------------------------------------


def _set_joint(leg: str, joint: str) -> Callable[[MetricContext], MetricValue]:
    def compute(ctx: MetricContext) -> MetricValue:
        front, rear = _legs(ctx)
        side = front if leg == "front" else rear
        d = ctx.events.direction
        chain = {
            "knee": (f"{side}_hip", f"{side}_knee", f"{side}_ankle"),
            "hip": ("mid_shoulder", f"{side}_hip", f"{side}_knee"),
        }[joint]
        times = _set_times(ctx)
        value, used = _series(
            ctx, times, lambda t: joint_angle(*(point_at(ctx.seq, k, t, d) for k in chain))
        )
        n = used.size
        unc = angle_uncertainty(
            ctx.noise_px,
            _median_len(ctx, chain[0], chain[1], used),
            _median_len(ctx, chain[1], chain[2], used),
        )
        kps = chain
        return MetricValue(
            metric_id=f"set_{leg}_{joint}_angle",
            value=round(value, 1),
            unit="deg",
            uncertainty=round(unc, 1),
            confidence=round(_confidence(ctx, kps, used), 2),
            side=str(side),  # type: ignore[arg-type]
            note=f"median over {n} frames of the set position",
        )

    return compute


def _set_segment(segment: str, leg: str | None) -> Callable[[MetricContext], MetricValue]:
    def compute(ctx: MetricContext) -> MetricValue:
        d = ctx.events.direction
        if segment == "trunk":
            distal, proximal, side = "mid_hip", "mid_shoulder", None
        else:
            front, rear = _legs(ctx)
            s = front if leg == "front" else rear
            distal, proximal, side = f"{s}_ankle", f"{s}_knee", str(s)
        times = _set_times(ctx)
        value, used = _series(
            ctx,
            times,
            lambda t: segment_angle(
                point_at(ctx.seq, distal, t, d), point_at(ctx.seq, proximal, t, d)
            ),
        )
        metric_id = "set_trunk_angle" if segment == "trunk" else f"set_{leg}_shank_angle"
        length = _median_len(ctx, distal, proximal, used)
        return MetricValue(
            metric_id=metric_id,
            value=round(value, 1),
            unit="deg",
            uncertainty=round(angle_uncertainty(ctx.noise_px, length), 1),
            confidence=round(_confidence(ctx, (distal, proximal), used), 2),
            side=side,  # type: ignore[arg-type]
            note=f"median over {used.size} frames of the set position",
        )

    return compute


_ANGLE_SENS = (
    "2D sagittal angle: under-/over-estimated when the camera is not perpendicular to the lane "
    "(error grows with the view-angle deviation). Not affected by the frame rate or calibration."
)

for _leg in ("front", "rear"):
    for _joint, _kps in (("knee", ("hip", "knee", "ankle")), ("hip", ("shoulder", "hip", "knee"))):
        metric(
            f"set_{_leg}_{_joint}_angle",
            name_en=f"{_leg.capitalize()} {_joint} angle in the set position",
            name_fr=f"Angle {'du genou' if _joint == 'knee' else 'de hanche'} "
            f"{'avant' if _leg == 'front' else 'arrière'} en position « prêts »",
            phase="set",
            unit="deg",
            definition=f"Included {_joint} joint angle of the {_leg} (block) leg, median over the "
            "set position; extension positive, 180° = fully extended.",
            formula=(
                "angle(hip→knee, ankle→knee)"
                if _joint == "knee"
                else "angle(hip→mid-shoulder, hip→knee)"
            ),
            keypoints=tuple(f"{_leg}_{k}" for k in _kps),
            sensitivity=_ANGLE_SENS,
        )(_set_joint(_leg, _joint))

metric(
    "set_trunk_angle",
    name_en="Trunk angle in the set position",
    name_fr="Angle du tronc en position « prêts »",
    phase="set",
    unit="deg",
    definition="Segment angle of mid-hip→mid-shoulder, anticlockwise from the forward horizontal "
    "(negative = shoulders below the hips), median over the set position.",
    formula="atan2(Y_shoulder - Y_hip, X_shoulder - X_hip) in the sagittal frame",
    keypoints=("left_hip", "right_hip", "left_shoulder", "right_shoulder"),
    sensitivity=_ANGLE_SENS,
)(_set_segment("trunk", None))

for _leg in ("front", "rear"):
    metric(
        f"set_{_leg}_shank_angle",
        name_en=f"{_leg.capitalize()} shank angle in the set position",
        name_fr=f"Angle du tibia {'avant' if _leg == 'front' else 'arrière'} en position « prêts »",
        phase="set",
        unit="deg",
        definition=f"Segment angle of ankle→knee of the {_leg} leg, anticlockwise from the forward "
        "horizontal, median over the set position.",
        formula="atan2(Y_knee - Y_ankle, X_knee - X_ankle) in the sagittal frame",
        keypoints=(f"{_leg}_ankle", f"{_leg}_knee"),
        sensitivity=_ANGLE_SENS,
    )(_set_segment("shank", _leg))


# --- timing ---------------------------------------------------------------------------------


def _duration(
    metric_id: str, start: Callable[[MetricContext], Event], end: Callable[[MetricContext], Event]
) -> Callable[[MetricContext], MetricValue]:
    def compute(ctx: MetricContext) -> MetricValue:
        a, b = start(ctx), end(ctx)
        warned = bool(ctx.events.warnings)
        conf = TIME_CONFIDENCE[1] if warned else TIME_CONFIDENCE[0]
        if metric_id == "reaction_time":
            conf = min(conf, 0.5)  # hand clap, not a gun
        note = ""
        fps = ctx.events.fps
        if metric_id.startswith(("contact", "flight")) and fps < MIN_TIMING_FPS:
            conf = min(conf, LOW_FPS_CONFIDENCE)
            note = (
                f"{fps:.0f} fps: one frame is {1000 / fps:.0f} ms, too coarse for a ground "
                f"contact or flight; film at 60 fps"
            )
        return MetricValue(
            metric_id=metric_id,
            value=round(b.t - a.t, 4),
            unit="s",
            uncertainty=round(float(np.hypot(a.uncertainty_s, b.uncertainty_s)), 4),
            confidence=conf,
            side=b.side if metric_id.startswith(("contact", "flight")) else None,
            note=note,
        )

    return compute


def _ev(name: EventName) -> Callable[[MetricContext], Event]:
    return lambda ctx: _event(ctx, name)


def _contact(step: int, which: str) -> Callable[[MetricContext], Event]:
    def get(ctx: MetricContext) -> Event:
        for c in ctx.events.contacts:
            if c.step == step:
                return c.touchdown if which == "td" else c.toe_off
        raise ValueError(f"step {step} contact not detected")

    return get


_TIME_SENS = (
    "Timing: resolution limited by the frame rate (±1 frame of 16.7 ms at 60 fps before sub-frame "
    "interpolation); uncertainty propagated from the two events. Not affected by calibration."
)
_CONTACT_SENS = (
    _TIME_SENS + " Below 50 fps a contact or flight spans only a few frames: confidence 0.25, "
    "shown and compared but never advised (ADR 0019)."
)

_FM, _RFO, _FFO = _ev("first_movement"), _ev("rear_foot_off"), _ev("front_foot_off")
for _id, _name_en, _name_fr, _def, _a, _b, _phase in (
    ("reaction_time", "Reaction time", "Temps de réaction",
     "Start signal (clap) to first movement.", _ev("start_signal"), _FM, "block"),
    ("double_leg_push_time", "Double-leg push time", "Temps de poussée sur deux jambes",
     "First movement to rear-foot block exit.", _FM, _RFO, "block"),
    ("single_leg_push_time", "Single-leg push time", "Temps de poussée sur une jambe",
     "Rear-foot to front-foot block exit.", _RFO, _FFO, "block"),
    ("block_time", "Block time", "Temps de blocs",
     "First movement to front-foot block exit.", _FM, _FFO, "block"),
):  # fmt: skip
    metric(
        _id,
        name_en=_name_en,
        name_fr=_name_fr,
        phase=_phase,  # type: ignore[arg-type]
        unit="s",
        definition=_def,
        formula="t(end event) - t(start event)",
        keypoints=(),
        sensitivity=_TIME_SENS,
    )(_duration(_id, _a, _b))

for _k in range(1, 5):
    _p: Phase = f"step_{_k}"  # type: ignore[assignment]
    metric(
        f"contact_time_{_k}",
        name_en=f"Contact time, step {_k}",
        name_fr=f"Temps de contact, appui {_k}",
        phase=_p,
        unit="s",
        definition=f"Touchdown to toe-off of ground contact {_k} after block exit.",
        formula="t(toe-off k) - t(touchdown k)",
        keypoints=("big_toe", "small_toe"),
        sensitivity=_CONTACT_SENS,
    )(_duration(f"contact_time_{_k}", _contact(_k, "td"), _contact(_k, "to")))
    metric(
        f"flight_time_{_k}",
        name_en=f"Flight time before step {_k}",
        name_fr=f"Temps de vol avant l'appui {_k}",
        phase=_p,
        unit="s",
        definition="Front-foot block exit to first touchdown."
        if _k == 1
        else f"Toe-off of contact {_k - 1} to touchdown of contact {_k}.",
        formula="t(touchdown k) - t(previous take-off)",
        keypoints=("big_toe", "small_toe"),
        sensitivity=_CONTACT_SENS,
    )(
        _duration(
            f"flight_time_{_k}",
            _ev("front_foot_off") if _k == 1 else _contact(_k - 1, "to"),
            _contact(_k, "td"),
        )
    )


# --- first stance (GC1) kinematics ----------------------------------------------------------


#: Timing term dominating the noise term by this factor lowers the confidence.
TIMING_DOMINANCE = 2.0


def _gc1(quantity: str, instant: str) -> Callable[[MetricContext], MetricValue]:
    """First-stance angle at touchdown/toe-off.

    Its uncertainty combines keypoint noise with the event timing error: the limbs rotate fast at
    touchdown and toe-off (thigh separation ~1000°/s), so ±12 ms of toe-off timing alone can mean
    ±10°. The angular rate is taken by central difference around the event.
    """

    def compute(ctx: MetricContext) -> MetricValue:
        c = next((c for c in ctx.events.contacts if c.step == 1), None)
        if c is None:
            raise ValueError("first ground contact not detected")
        ev = c.touchdown if instant == "td" else c.toe_off
        t, d = ev.t, ctx.events.direction
        stance, swing = Side(c.side), Side(c.side).other

        def p(name: str, at: float) -> FloatArray:
            return point_at(ctx.seq, name, at, d)

        segments: list[tuple[str, str]]
        if quantity == "trunk":
            segments = [("mid_hip", "mid_shoulder")]
            side = None

            def angle(at: float) -> float:
                return segment_angle(p("mid_hip", at), p("mid_shoulder", at))
        elif quantity == "shank":
            segments = [(f"{stance}_ankle", f"{stance}_knee")]
            side = str(stance)

            def angle(at: float) -> float:
                return segment_angle(p(f"{stance}_ankle", at), p(f"{stance}_knee", at))
        else:  # thigh separation: swing thigh minus contact thigh segment angle
            segments = [(f"{swing}_knee", f"{swing}_hip"), (f"{stance}_knee", f"{stance}_hip")]
            side = str(stance)

            def angle(at: float) -> float:
                swing_angle = segment_angle(p(f"{swing}_knee", at), p(f"{swing}_hip", at))
                contact_angle = segment_angle(p(f"{stance}_knee", at), p(f"{stance}_hip", at))
                return wrap_deg(swing_angle - contact_angle)

        value = angle(t)
        noise_unc = angle_uncertainty(ctx.noise_px, *(_seg_len(ctx, a, b, t) for a, b in segments))
        dt = float(np.median(np.diff(ctx.seq.t)))
        try:
            rate = wrap_deg(angle(t + dt) - angle(t - dt)) / (2 * dt)
        except ValueError:  # at the edge of the visible interval: one-sided difference
            rate = wrap_deg(angle(t) - angle(t - dt)) / dt
        timing_unc = abs(rate) * ev.uncertainty_s
        unc = float(np.hypot(noise_unc, timing_unc))
        keypoints = tuple(k for seg in segments for k in seg)
        conf = _confidence(ctx, keypoints, np.array([t]))
        if timing_unc > TIMING_DOMINANCE * noise_unc:
            conf = min(conf, 0.7)
        quantity_id = "thigh_separation" if quantity == "thigh" else f"{quantity}_angle"
        return MetricValue(
            metric_id=f"gc1_{quantity_id}_{instant}",
            value=round(value, 1),
            unit="deg",
            uncertainty=round(unc, 1),
            confidence=round(conf, 2),
            side=side,  # type: ignore[arg-type]
            note=f"±{timing_unc:.1f}° from event timing (rate {rate:.0f}°/s)",
        )

    return compute


_GC1 = {
    "trunk": ("Trunk angle", "Angle du tronc",
              "Segment angle of mid-hip→mid-shoulder, anticlockwise from the forward horizontal.",
              "atan2 of mid-hip→mid-shoulder",
              ("left_hip", "right_hip", "left_shoulder", "right_shoulder")),
    "shank": ("Shank angle of the contact leg", "Angle du tibia de la jambe d'appui",
              "Segment angle of ankle→knee of the contact leg, anticlockwise from the forward "
              "horizontal.", "atan2 of ankle→knee", ("ankle", "knee")),
    "thigh": ("Thigh separation", "Écartement des cuisses",
              "Swing-thigh minus contact-thigh segment angle (knee→hip), wrapped to ±180°.",
              "angle(swing knee→hip) - angle(contact knee→hip)", ("hip", "knee")),
}  # fmt: skip

for _q, (_en, _fr, _definition, _formula, _kp) in _GC1.items():
    for _inst, _inst_en, _inst_fr in (
        ("td", "touchdown", "au poser"),
        ("to", "toe-off", "au décoller"),
    ):
        _mid = f"gc1_{'thigh_separation' if _q == 'thigh' else _q + '_angle'}_{_inst}"
        metric(
            _mid,
            name_en=f"{_en} at first {_inst_en}",
            name_fr=f"{_fr} {_inst_fr} du premier appui",
            phase="step_1",
            unit="deg",
            definition=f"{_definition} Sampled at the first-contact {_inst_en} (sub-frame).",
            formula=_formula,
            keypoints=_kp,
            sensitivity=_ANGLE_SENS + " Also inherits the event timing uncertainty (fast motion).",
        )(_gc1(_q, _inst))
