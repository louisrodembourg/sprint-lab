"""Synthetic block start with exactly known event times (ground truth for the event benchmark).

Side view, image coordinates (y down). Body height ``H`` pixels ≈ 1.8 m. The athlete holds the set
position, starts moving at ``t_move``, the rear foot leaves the block at ``t_rear_off``, the front
foot at ``t_front_off`` (block exit), then four ground contacts alternate rear/front leg.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import numpy.typing as npt

from sprintlab.io.keypoints import PoseSequence
from sprintlab.pose.skeleton import HALPE26, INDEX

H = 300.0  # body height in pixels
PX_PER_M = H / 1.8
GROUND_Y = 420.0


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


def _smoothstep(u: npt.NDArray[np.float64]) -> npt.NDArray[np.float64]:
    u = np.clip(u, 0.0, 1.0)
    out: npt.NDArray[np.float64] = u * u * (3 - 2 * u)
    return out


def synthetic_start(
    truth: StartTruth | None = None,
    fps: float = 60.0,
    duration: float = 2.1,
    direction: int = 1,
    front: str = "left",
    noise_px: float = 1.0,
    seed: int = 0,
) -> PoseSequence:
    truth = truth or StartTruth()
    t = np.arange(0.0, duration, 1.0 / fps)
    n = t.size
    rng = np.random.default_rng(seed)
    x0 = 150.0 if direction > 0 else 650.0

    # Centre of mass: still in the set position, then accelerating (≈ 5 m/s² → 0.9 h/s²).
    tau = np.clip(t - truth.t_move, 0.0, None)
    hip_fwd = 0.5 * 5.0 * PX_PER_M * tau**2
    hip_x = x0 + direction * (0.35 * H + hip_fwd)
    hip_y = GROUND_Y - 0.45 * H + 0.2 * H * _smoothstep(tau / 0.8)  # rises out of the blocks
    sh_x = hip_x + direction * 0.30 * H * (1 - 0.3 * _smoothstep(tau / 1.0))
    sh_y = hip_y - 0.15 * H - 0.15 * H * _smoothstep(tau / 1.0)

    # Feet: positions on the ground, swing as a smooth arc between consecutive supports.
    block = {"front": x0 + direction * 0.25 * H, "rear": x0 + direction * 0.05 * H}
    supports: dict[str, list[tuple[float, float, float]]] = {
        "rear": [(0.0, truth.t_rear_off, block["rear"])],
        "front": [(0.0, truth.t_front_off, block["front"])],
    }
    for leg, td, to in truth.contacts:
        i = round(td * fps)
        land_x = hip_x[min(i, n - 1)] + direction * 0.05 * H  # just ahead of the hips
        supports[leg].append((td, to, land_x))

    foot = {leg: np.zeros((n, 2)) for leg in ("rear", "front")}
    for leg, sup in supports.items():
        for k, (td, to, fx) in enumerate(sup):
            stance = (t >= td) & (t <= to)
            foot[leg][stance] = [fx, GROUND_Y]
            if k + 1 < len(sup):
                nxt_td, _, nxt_x = sup[k + 1]
                swing = (t > to) & (t < nxt_td)
                u = (t[swing] - to) / (nxt_td - to)
                foot[leg][swing, 0] = fx + (nxt_x - fx) * _smoothstep(u)
                foot[leg][swing, 1] = GROUND_Y - 0.18 * H * np.sin(np.pi * u)
            else:
                after = t > to  # leaves the ground smoothly (zero velocity at toe-off)
                u = t[after] - to
                foot[leg][after, 0] = fx + direction * 8.0 * PX_PER_M * u * _smoothstep(u / 0.12)
                foot[leg][after, 1] = GROUND_Y - 0.18 * H * _smoothstep(u / 0.12)

    xy = np.zeros((n, len(HALPE26), 2))
    for name in HALPE26:  # head/arms follow the shoulders
        xy[:, INDEX[name]] = np.stack([sh_x, sh_y - 0.05 * H], axis=1)
    for side in ("left", "right"):
        xy[:, INDEX[f"{side}_shoulder"]] = np.stack([sh_x, sh_y], 1)
        xy[:, INDEX[f"{side}_hip"]] = np.stack([hip_x, hip_y], 1)
    xy[:, INDEX["hip"]] = np.stack([hip_x, hip_y], 1)
    legs = {front: "front", ("right" if front == "left" else "left"): "rear"}
    for side, leg in legs.items():
        f = foot[leg]
        fwd = direction * 0.06 * H
        xy[:, INDEX[f"{side}_big_toe"]] = f + np.array([fwd, 0.0])
        xy[:, INDEX[f"{side}_small_toe"]] = f + np.array([0.8 * fwd, 0.0])
        xy[:, INDEX[f"{side}_heel"]] = f + np.array([-0.5 * fwd, -0.02 * H])
        xy[:, INDEX[f"{side}_ankle"]] = f + np.array([0.0, -0.05 * H])
        knee = (f + np.stack([hip_x, hip_y], 1)) / 2 + np.array([direction * 0.08 * H, 0.0])
        xy[:, INDEX[f"{side}_knee"]] = knee
    xy += rng.normal(0.0, noise_px, xy.shape)
    return PoseSequence(
        frame=np.arange(n, dtype=np.int64),
        t=t,
        xy=xy,
        conf=np.full((n, len(HALPE26)), 0.9),
        bbox=np.tile([0.0, GROUND_Y - H, 800.0, GROUND_Y], (n, 1)),
        keypoint_names=HALPE26,
        meta={"synthetic": True},
    )
