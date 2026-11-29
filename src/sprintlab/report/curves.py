"""Angle curves over the start (trunk, front and rear knee) for the report charts."""

from __future__ import annotations

from collections.abc import Callable

import numpy as np

from sprintlab.events.model import StartEvents
from sprintlab.geometry.orientation import Side
from sprintlab.io.keypoints import PoseSequence
from sprintlab.metrics.kinematics import FloatArray, joint_angle, point_at, segment_angle
from sprintlab.report.model import Curve

#: Seconds shown before the set position and after the last detected toe-off.
MARGIN_S = 0.2
_FR = {Side.LEFT: "gauche", Side.RIGHT: "droite"}


def _window(seq: PoseSequence, events: StartEvents) -> tuple[float, float]:
    start = events.set_window[0] - MARGIN_S
    end = events.contacts[-1].toe_off.t + MARGIN_S if events.contacts else float(seq.t[-1])
    return max(start, float(seq.t[0])), min(end, float(seq.t[-1]))


def angle_curves(seq: PoseSequence, events: StartEvents) -> list[Curve]:
    """Trunk segment angle and front / rear knee joint angles on every frame of the start."""
    d = events.direction
    front = Side(events.front_leg)
    rear = front.other
    lo, hi = _window(seq, events)
    times = seq.t[(seq.t >= lo) & (seq.t <= hi)]

    def at(name: str, t: float) -> FloatArray:
        return point_at(seq, name, t, d)

    def knee(side: Side) -> Callable[[float], float]:
        return lambda t: joint_angle(
            at(f"{side}_hip", t), at(f"{side}_knee", t), at(f"{side}_ankle", t)
        )

    specs: list[tuple[str, str, str, Callable[[float], float]]] = [
        (
            "trunk",
            "Trunk angle",
            "Angle du buste",
            lambda t: segment_angle(at("mid_hip", t), at("mid_shoulder", t)),
        ),
        ("front_knee", f"Front knee ({front})", f"Genou avant ({_FR[front]})", knee(front)),
        ("rear_knee", f"Rear knee ({rear})", f"Genou arrière ({_FR[rear]})", knee(rear)),
    ]
    curves = []
    for curve_id, en, fr, fn in specs:
        values: list[float | None] = []
        for t in times:
            try:
                v = fn(float(t))
            except ValueError:
                values.append(None)
                continue
            values.append(round(v, 2) if np.isfinite(v) else None)
        curves.append(
            Curve(
                curve_id=curve_id,
                name_en=en,
                name_fr=fr,
                t=[round(float(t), 4) for t in times],
                values=values,
            )
        )
    return curves
