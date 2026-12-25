"""Synthetic block start with exactly known event times (ground truth for the event benchmark).

Side view, image coordinates (y down), athlete of stature ``H`` pixels (≈ 1.8 m). The skeleton
uses anthropometric proportions (Winter 2009: ankle 0.039 H, knee 0.285 H, hip 0.530 H, shoulder
0.818 H) with knees solved by two-link inverse kinematics, so segment lengths, posture and the
bounding box (derived from the keypoints) behave like real pose output.

The athlete holds the set position, starts moving at ``t_move``, the rear toe leaves its block at
``t_rear_off``, the front toe at ``t_front_off``, then four ground contacts alternate rear/front.

``realistic=True`` adds what real pose estimation produces and the review of the first version
showed the detector must survive: hands / far arm dropping out in the set position, heels lifting
during the push while the toes stay on the pedals, pedals raised above the track, and optionally a
contact of the far-side foot hidden by the near leg (``hide_contact``). ``glitch_rate`` adds the
other failure of pose models: a keypoint jumping elsewhere for 1-2 frames. ``toe_drift`` moves the
toe point during the push, before the foot leaves: on real 240 fps starts the shoe is loaded, then
rolls on its tip, and the point drifts by 2-5 % of stature (ADR 0021).

``random_truth`` draws a different start each time. With one fixed set of event times, 20 noise
seeds measure the same start 20 times: every event always falls at the same place between two
frames, and the bias of the detector is partly the bias of that one alignment.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import numpy.typing as npt

from sprintlab.io.keypoints import PoseSequence
from sprintlab.pose.skeleton import HALPE26, INDEX, LOWER_LIMB

FloatArray = npt.NDArray[np.float64]

H = 300.0  # stature in pixels
PX_PER_M = H / 1.8
GROUND_Y = 420.0
SHANK, THIGH, TRUNK, HEAD = 0.246 * H, 0.245 * H, 0.288 * H, 0.182 * H
ANKLE_H = 0.039 * H


@dataclass
class StartTruth:
    t_move: float = 0.60
    t_rear_off: float = 0.78
    t_front_off: float = 0.98
    #: (leg, touchdown, toe-off) — leg is "rear" or "front" (block position)
    contacts: list[tuple[str, float, float]] = field(
        default_factory=lambda: [
            ("rear", 1.04, 1.235),
            ("front", 1.29, 1.465),
            ("rear", 1.52, 1.68),
            ("front", 1.74, 1.89),
        ]
    )


def random_truth(rng: np.random.Generator) -> StartTruth:
    """Event times of a varied start: random position between two frames, push, contact and flight
    durations.

    The ranges are spread around ``StartTruth`` to vary the simulation; they are not norms.
    """
    move = 0.60 + rng.uniform(0.0, 1 / 30)  # any phase within a 30 fps frame
    rear_off = move + rng.uniform(0.14, 0.22)
    front_off = move + rng.uniform(0.34, 0.42)
    contacts, t = [], front_off
    for leg, mean_contact in (("rear", 0.195), ("front", 0.175), ("rear", 0.16), ("front", 0.15)):
        touchdown = t + rng.uniform(0.045, 0.075)
        t = touchdown + mean_contact + rng.uniform(-0.02, 0.02)
        contacts.append((leg, float(touchdown), float(t)))
    return StartTruth(float(move), float(rear_off), float(front_off), contacts)


def _smoothstep(u: FloatArray) -> FloatArray:
    u = np.clip(u, 0.0, 1.0)
    out: FloatArray = u * u * (3 - 2 * u)
    return out


def _knee(hip: FloatArray, ankle: FloatArray, direction: int) -> FloatArray:
    """Two-link IK (thigh, shank), knee bent forward; straight leg if out of reach."""
    v = ankle - hip
    d = np.clip(np.linalg.norm(v, axis=1), 1e-6, THIGH + SHANK - 1e-6)
    u = v / np.linalg.norm(v, axis=1, keepdims=True)
    a = (THIGH**2 - SHANK**2 + d**2) / (2 * d)
    off = np.sqrt(np.clip(THIGH**2 - a**2, 0.0, None))
    normal = np.stack([-u[:, 1], u[:, 0]], axis=1)
    normal *= np.sign(normal[:, 0] * direction)[:, None] + (normal[:, 0] == 0)[:, None]
    knee: FloatArray = hip + u * a[:, None] + normal * off[:, None]
    return knee


def synthetic_start(
    truth: StartTruth | None = None,
    fps: float = 60.0,
    duration: float = 2.1,
    direction: int = 1,
    front: str = "left",
    noise_px: float = 1.0,
    seed: int = 0,
    realistic: bool = False,
    hide_contact: int | None = None,
    glitch_rate: float = 0.0,
    toe_drift: tuple[float, float] = (0.0, 0.0),
) -> PoseSequence:
    """``glitch_rate``: probability, per leg keypoint and frame, that a 1-2 frame jump starts.
    ``toe_drift``: (forward, up) drift of both toe points at their foot-off, in statures."""
    truth = truth or StartTruth()
    t = np.arange(0.0, duration, 1.0 / fps)
    n = t.size
    rng = np.random.default_rng(seed)
    x0 = 150.0 if direction > 0 else 650.0
    block_lift = 0.03 * H if realistic else 0.0

    # Hips: still in the set position, then accelerating (≈ 5 m/s²) and rising out of the blocks.
    tau = np.clip(t - truth.t_move, 0.0, None)
    hip_x = x0 + direction * (0.35 * H + 0.5 * 5.0 * PX_PER_M * tau**2)
    hip_y = GROUND_Y - 0.43 * H - 0.12 * H * _smoothstep(tau / 0.8)
    hip = np.stack([hip_x, hip_y], 1)
    # Trunk angle above horizontal: about -10° in the set position (shoulders below the hips at
    # this height), rising to ~45° during the first steps.
    theta = np.deg2rad(-10 + 55 * _smoothstep(tau / 1.0))
    shoulder = hip + TRUNK * np.stack([direction * np.cos(theta), -np.sin(theta)], 1)
    head = shoulder + HEAD * np.stack([direction * np.cos(theta), -np.sin(theta)], 1)

    # Toes: on the pedals, then swinging between consecutive ground supports.
    block = {"front": x0 + direction * 0.30 * H, "rear": x0 + direction * 0.08 * H}
    supports: dict[str, list[tuple[float, float, float, float]]] = {
        "rear": [(0.0, truth.t_rear_off, block["rear"], GROUND_Y - block_lift)],
        "front": [(0.0, truth.t_front_off, block["front"], GROUND_Y - block_lift)],
    }
    for leg, td, to in truth.contacts:
        i = min(round(td * fps), n - 1)
        supports[leg].append((td, to, hip_x[i] + direction * 0.05 * H, GROUND_Y))

    toe = {leg: np.zeros((n, 2)) for leg in ("rear", "front")}
    for leg, sup in supports.items():
        for k, (td, to, fx, fy) in enumerate(sup):
            stance = (t >= td) & (t <= to)
            toe[leg][stance] = [fx, fy]
            if k + 1 < len(sup):
                nxt_td, _, nxt_x, nxt_y = sup[k + 1]
                swing = (t > to) & (t < nxt_td)
                u = (t[swing] - to) / (nxt_td - to)
                toe[leg][swing, 0] = fx + (nxt_x - fx) * _smoothstep(u)
                toe[leg][swing, 1] = fy + (nxt_y - fy) * u - 0.18 * H * np.sin(np.pi * u)
            else:
                after = t > to  # leaves the ground smoothly
                u = t[after] - to
                toe[leg][after, 0] = fx + direction * 8.0 * PX_PER_M * u * _smoothstep(u / 0.12)
                toe[leg][after, 1] = fy - 0.18 * H * _smoothstep(u / 0.12)
        # The toe point drifts during the push, then the swing absorbs the offset.
        off, landing = sup[0][1], sup[1][0] if len(sup) > 1 else duration
        share = _smoothstep((t - truth.t_move) / (off - truth.t_move))
        share *= 1 - _smoothstep((t - off) / (landing - off))
        toe[leg] += share[:, None] * np.array([direction * toe_drift[0], -toe_drift[1]]) * H

    xy = np.full((n, len(HALPE26), 2), np.nan)
    conf = np.full((n, len(HALPE26)), 0.9)
    near = "right" if direction > 0 else "left"  # side facing the camera
    for side in ("left", "right"):
        xy[:, INDEX[f"{side}_shoulder"]] = shoulder
        xy[:, INDEX[f"{side}_hip"]] = hip
        hands = (
            shoulder
            + np.array([direction * 0.02 * H, 0.0])
            + np.stack([np.zeros(n), np.full(n, 0.30 * H)], 1) * np.cos(theta)[:, None]
        )
        xy[:, INDEX[f"{side}_elbow"]] = (shoulder + hands) / 2
        xy[:, INDEX[f"{side}_wrist"]] = hands
    xy[:, INDEX["hip"]] = hip
    xy[:, INDEX["neck"]] = shoulder
    xy[:, INDEX["head"]] = head
    for name in ("nose", "left_eye", "right_eye", "left_ear", "right_ear"):
        xy[:, INDEX[name]] = shoulder + 0.75 * (head - shoulder)

    legs = {front: "front", ("right" if front == "left" else "left"): "rear"}
    for side, leg in legs.items():
        tp = toe[leg].copy()
        fwd = np.array([direction * 0.13 * H, 0.0])
        heel = tp - fwd
        if realistic:  # heel rises during the push while the toe stays on the pedal
            off = truth.t_rear_off if leg == "rear" else truth.t_front_off
            lift = _smoothstep((t - truth.t_move) / max(off - truth.t_move, 1e-3)) * (t <= off)
            heel[:, 1] -= 0.06 * H * lift
        ankle = heel + 0.35 * (tp - heel) + np.array([0.0, -ANKLE_H])
        xy[:, INDEX[f"{side}_big_toe"]] = tp
        xy[:, INDEX[f"{side}_small_toe"]] = tp - 0.15 * fwd
        xy[:, INDEX[f"{side}_heel"]] = heel
        xy[:, INDEX[f"{side}_ankle"]] = ankle
        xy[:, INDEX[f"{side}_knee"]] = _knee(hip, ankle, direction)

    xy += rng.normal(0.0, noise_px, xy.shape)

    if realistic:
        far = "left" if near == "right" else "right"
        in_set = t < truth.t_move
        # Hands on the track and the far arm behind the body drop out on and off.
        for name in (f"{far}_wrist", f"{far}_elbow", f"{near}_wrist"):
            flicker = in_set & (rng.random(n) < 0.4)
            conf[flicker, INDEX[name]] = 0.1
    if glitch_rate > 0:
        for name in LOWER_LIMB:
            for g in np.flatnonzero(rng.random(n) < glitch_rate):
                angle, size = rng.uniform(0, 2 * np.pi), rng.uniform(0.25, 0.6) * H
                jump = size * np.array([np.cos(angle), np.sin(angle)])
                xy[g : g + int(rng.integers(1, 3)), INDEX[name]] += jump
    if hide_contact is not None:
        leg, td, to = truth.contacts[hide_contact - 1]
        side = next(s for s, lg in legs.items() if lg == leg)
        hidden = (t >= td - 0.02) & (t <= to + 0.02)
        for part in ("big_toe", "small_toe", "heel", "ankle"):
            conf[hidden, INDEX[f"{side}_{part}"]] = 0.05

    bbox = np.stack(
        [
            np.nanmin(xy[..., 0], axis=1),
            np.nanmin(xy[..., 1], axis=1),
            np.nanmax(xy[..., 0], axis=1),
            np.nanmax(xy[..., 1], axis=1),
        ],
        axis=1,
    )
    return PoseSequence(
        frame=np.arange(n, dtype=np.int64),
        t=t,
        xy=xy,
        conf=conf,
        bbox=bbox,
        keypoint_names=HALPE26,
        meta={"synthetic": True, "realistic": realistic, "stature_px": H},
    )
