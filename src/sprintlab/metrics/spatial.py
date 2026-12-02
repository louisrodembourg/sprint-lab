"""Distances and speed: step lengths, foot-to-CM distance at touchdown, CM speed at block exit.

Distances come in two forms (CLAUDE.md convention):

- **metres**, which need the pixel → metre scale (ADR 0015: cones, else anthropometry);
- **ratios** to the athlete's thigh + shank length measured in pixels in the set position, which
  need no calibration at all (both lengths are on the same image plane).

The foot position is the middle of heel and big toe (the foot segment of de Leva 1996 runs heel →
toe tip); the centre of mass is the whole-body CM of ``sprintlab.geometry.com``. No published norm
is entered for these metrics yet (``norm: none``): they are measured and shown, never ranked.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np

from sprintlab.events.model import Contact
from sprintlab.geometry.orientation import to_sagittal
from sprintlab.metrics.core import MetricContext, MetricValue, Phase, Unit, metric
from sprintlab.metrics.kinematics import FloatArray, point_at

#: Confidence factor of the scale: cones with the camera distance > cones alone > anthropometry.
SCALE_CONFIDENCE = {"cones": 1.0, "cones_no_depth": 0.7, "anthropometric": 0.6}
#: Half-window of the linear fit giving the CM speed at an event (s): 5 frames at 60 fps.
SPEED_HALF_WINDOW_S = 0.04


def _contact(ctx: MetricContext, step: int) -> Contact:
    c = next((c for c in ctx.events.contacts if c.step == step), None)
    if c is None:
        raise ValueError(f"contact {step} not detected")
    return c


def _foot_x(ctx: MetricContext, side: str, t: float) -> float:
    """Sagittal x (px) of the middle of heel and big toe of ``side`` at ``t``."""
    d = ctx.events.direction
    heel = point_at(ctx.seq, f"{side}_heel", t, d)
    toe = point_at(ctx.seq, f"{side}_big_toe", t, d)
    return float((heel[0] + toe[0]) / 2)


def _set_foot_x(ctx: MetricContext, side: str) -> float:
    """Median foot position during the set position (the foot is still on the ground)."""
    start = ctx.events.set_window[0]
    first = ctx.events.get("first_movement")
    end = first.t if first is not None else ctx.events.set_window[1]
    xs = []
    for t in ctx.seq.t[(ctx.seq.t >= start) & (ctx.seq.t < end)]:
        try:
            xs.append(_foot_x(ctx, side, float(t)))
        except ValueError:
            continue
    if not xs:
        raise ValueError(f"{side} foot not visible in the set position")
    return float(np.median(xs))


def _com_series(ctx: MetricContext) -> tuple[FloatArray, FloatArray]:
    """(t, sagittal CM in px) over the frames where the CM is known."""
    if ctx.com is None:
        raise ValueError("centre of mass not computed")
    ok = np.all(np.isfinite(ctx.com), axis=1)
    if ok.sum() < 3:
        raise ValueError("centre of mass known on too few frames")
    return ctx.seq.t[ok], to_sagittal(ctx.com[ok], ctx.events.direction)


def _com_x(ctx: MetricContext, t: float) -> float:
    ts, xy = _com_series(ctx)
    if not ts[0] <= t <= ts[-1]:
        raise ValueError(f"centre of mass not available at t={t:.3f}s")
    return float(np.interp(t, ts, xy[:, 0]))


def _foot_conf(ctx: MetricContext, side: str, t: float) -> float:
    names = ctx.seq.keypoint_names
    row = int(np.clip(np.searchsorted(ctx.seq.t, t), 0, len(ctx.seq) - 1))
    idx = [names.index(f"{side}_{p}") for p in ("heel", "big_toe")]
    return float(np.clip(np.nanmean(ctx.seq.conf[row, idx]), 0.0, 1.0))


def _value(
    ctx: MetricContext,
    metric_id: str,
    px: float,
    unit: Unit,
    noise_px: float,
    conf: float,
    side: str | None,
) -> MetricValue:
    """A pixel distance as metres (scale) or as a ratio to the leg length (no calibration)."""
    if unit == "ratio":
        if not ctx.leg_px:
            raise ValueError("leg length in pixels unknown")
        value = px / ctx.leg_px
        unc = noise_px / ctx.leg_px
        note = "÷ thigh + shank length (set position)"
    else:
        if ctx.scale is None:
            raise ValueError("no calibration (cones or athlete profile)")
        value = px * ctx.scale.m_per_px
        unc = float(np.hypot(noise_px * ctx.scale.m_per_px, value * ctx.scale.rel_uncertainty))
        conf *= SCALE_CONFIDENCE[ctx.scale.method]
        note = f"scale: {ctx.scale.method}"
    return MetricValue(
        metric_id=metric_id,
        value=round(value, 3),
        unit=unit,
        uncertainty=round(unc, 3),
        confidence=round(conf, 2),
        side=side,  # type: ignore[arg-type]
        note=note,
    )


def _step_length(step: int, unit: Unit) -> Callable[[MetricContext], MetricValue]:
    def compute(ctx: MetricContext) -> MetricValue:
        c = _contact(ctx, step)
        x = _foot_x(ctx, c.side, c.touchdown.t)
        if step == 1:
            front = ctx.events.front_leg
            prev, conf_prev = _set_foot_x(ctx, front), 0.9
        else:
            p = _contact(ctx, step - 1)
            prev = _foot_x(ctx, p.side, p.touchdown.t)
            conf_prev = _foot_conf(ctx, p.side, p.touchdown.t)
        conf = min(_foot_conf(ctx, c.side, c.touchdown.t), conf_prev)
        noise = float(np.sqrt(2) * ctx.noise_px)  # two foot positions
        suffix = "_ratio" if unit == "ratio" else ""
        return _value(ctx, f"step_length_{step}{suffix}", x - prev, unit, noise, conf, c.side)

    return compute


def _touchdown_distance(step: int, unit: Unit) -> Callable[[MetricContext], MetricValue]:
    def compute(ctx: MetricContext) -> MetricValue:
        c = _contact(ctx, step)
        t = c.touchdown.t
        px = _foot_x(ctx, c.side, t) - _com_x(ctx, t)
        noise = float(np.sqrt(2) * ctx.noise_px)
        suffix = "_ratio" if unit == "ratio" else ""
        return _value(
            ctx, f"touchdown_distance_{step}{suffix}", px, unit, noise,
            _foot_conf(ctx, c.side, t), c.side,
        )  # fmt: skip

    return compute


@metric(
    "com_speed_front_foot_off",
    name_en="Centre-of-mass speed at front foot off",
    name_fr="Vitesse du centre de masse à la sortie du pied avant",
    phase="block",
    unit="m/s",
    definition=(
        "Horizontal speed of the whole-body centre of mass (de Leva 1996 segment parameters) when "
        "the front foot leaves the ground or block: slope of a straight line fitted to the CM "
        f"position over ±{SPEED_HALF_WINDOW_S * 1000:.0f} ms around the event."
    ),
    formula="d(CM_x)/dt by least squares over the window, times m/px",
    keypoints=("all body segments", "heel", "big_toe"),
    sensitivity=(
        "Scale error (cones: ~2 %, without camera distance ~8 %, anthropometric ≥ 10 %) applies "
        "in full. Missing far-side limbs move the CM slightly (segments renormalised). The CM "
        "model assumes young adult proportions (Zatsiorsky's sample)."
    ),
    needs_scale=True,
)
def com_speed_front_foot_off(ctx: MetricContext) -> MetricValue:
    if ctx.scale is None:
        raise ValueError("no calibration (cones or athlete profile)")
    ev = ctx.events.get("front_foot_off")
    if ev is None:
        raise ValueError("front foot off not detected")
    ts, xy = _com_series(ctx)
    near = np.abs(ts - ev.t) <= SPEED_HALF_WINDOW_S + 1e-9
    if near.sum() < 3:
        raise ValueError("centre of mass not tracked around the front foot off")
    slope, _ = np.polyfit(ts[near], xy[near, 0], 1)
    resid = xy[near, 0] - np.polyval([slope, 0.0], ts[near])
    resid -= resid.mean()
    # Standard error of the slope from the fit residuals (px/s).
    dt = ts[near] - ts[near].mean()
    se = float(np.sqrt(np.sum(resid**2) / max(near.sum() - 2, 1) / np.sum(dt**2)))
    speed = float(slope) * ctx.scale.m_per_px
    unc = float(np.hypot(se * ctx.scale.m_per_px, speed * ctx.scale.rel_uncertainty))
    conf = 0.8 * SCALE_CONFIDENCE[ctx.scale.method]
    return MetricValue(
        metric_id="com_speed_front_foot_off",
        value=round(speed, 2),
        unit="m/s",
        uncertainty=round(unc, 2),
        confidence=round(conf, 2),
        note=f"scale: {ctx.scale.method}",
    )


_FOOT = "Foot position = middle of heel and big toe, sagittal x (running direction)."
_DIST_SENS = (
    "Out-of-plane error: a camera 15° off perpendicular shortens distances by ~3 % (cos 15°). "
    "Metres carry the scale uncertainty; ratios do not need calibration."
)


def _register(phase: Phase, step: int) -> None:
    for unit in ("m", "ratio"):
        u: Unit = "m" if unit == "m" else "ratio"
        suffix = "" if unit == "m" else "_ratio"
        per = "" if unit == "m" else " divided by the thigh + shank length (set position)"
        per_fr = "" if unit == "m" else " (÷ longueur cuisse + jambe)"
        first = (
            "from the front foot in the set position"
            if step == 1
            else f"from the touchdown of contact {step - 1}"
        )
        metric(
            f"step_length_{step}{suffix}",
            name_en=f"Step {step} length" + (" (ratio)" if suffix else ""),
            name_fr=f"Longueur de l'appui {step}{per_fr}",
            phase=phase,
            unit=u,
            definition=(
                f"Horizontal distance of the foot at touchdown of contact {step}, {first}{per}. "
                + _FOOT
            ),
            formula="foot_x(TD_k) - foot_x(previous support)",
            keypoints=("heel", "big_toe"),
            sensitivity=_DIST_SENS,
            needs_scale=unit == "m",
        )(_step_length(step, u))
        if step <= 2:
            metric(
                f"touchdown_distance_{step}{suffix}",
                name_en=f"Foot-to-CM distance at touchdown {step}" + (" (ratio)" if suffix else ""),
                name_fr=f"Distance pied - centre de masse au poser {step}{per_fr}",
                phase=phase,
                unit=u,
                definition=(
                    f"Horizontal distance from the centre of mass to the foot at touchdown of "
                    f"contact {step}{per}; positive = foot ahead of the CM. " + _FOOT
                ),
                formula="foot_x(TD) - CM_x(TD)",
                keypoints=("heel", "big_toe", "all body segments"),
                sensitivity=_DIST_SENS + " The CM inherits the de Leva model error.",
                needs_scale=unit == "m",
            )(_touchdown_distance(step, u))


for _step, _phase in ((1, "step_1"), (2, "step_2"), (3, "step_3"), (4, "step_4")):
    _register(_phase, _step)  # type: ignore[arg-type]
