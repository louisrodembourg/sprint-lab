"""Detect the events of a block start from (lightly) cleaned keypoints.

All thresholds are expressed in **body heights** (h) so they do not depend on camera distance; the
body height is the 95th percentile of the athlete's box height (upright posture after the start).

- **Set position**: the stillest 0.3 s window before the athlete clearly launches, extended while
  the trunk stays within its noise band. Its noise level calibrates the onset detection.
- **Onsets** (first movement, rear/front foot leaving the block): displacement from the set
  position follows ``c·(t - t0)²`` right after an onset (constant initial acceleration). ``t0`` is
  found by a least-squares "broken-stick" fit on the samples before a clear displacement threshold;
  this is far less biased than a plain threshold crossing, which fires late on a slowly rising
  signal.
- **Contacts**: the toe is (almost) still and on the ground. The ground line is fitted on the
  clip itself (tolerates a slightly tilted camera); touchdown/toe-off are the sub-frame crossings
  of the toe speed threshold.

Validated against synthetic starts with known event times (tests/events); real-video validation
uses hand-labelled events (docs/annotation-guide.md).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

from sprintlab.events.model import Contact, Event, EventName, StartEvents
from sprintlab.geometry.orientation import Side, front_leg, running_direction, to_sagittal
from sprintlab.io.keypoints import PoseSequence
from sprintlab.signal.filters import runs

FloatArray = npt.NDArray[np.float64]

LAUNCH_DISPLACEMENT = 0.25  # h: the trunk has clearly left the set position
STILL_WINDOW_S = 0.3
ONSET_FIT_WINDOW_S = 0.35  # samples used before the clear-displacement crossing
FOOT_OFF_DISPLACEMENT = 0.06  # h: the foot has clearly left its block
STANCE_SPEED = 1.0  # h/s: toe speed below this = candidate stance
MIN_STANCE_S = 0.06
GROUND_TOLERANCE = 0.06  # h: toe height above the fitted ground line during stance
MAX_STEPS = 4

#: ± uncertainty per event (s) = |bias| + sd on the synthetic benchmark at 60 fps
#: (``sprintlab bench-events``, docs/benchmarks/events-synthetic.md), never less than half a frame.
#: Lower bounds: real-video errors are larger and will be measured against hand-labelled events.
EVENT_UNCERTAINTY_S: dict[str, float] = {
    "set_start": 0.05,
    "first_movement": 0.026,
    "rear_foot_off": 0.009,
    "front_foot_off": 0.009,
    "touchdown": 0.004,
    "toe_off": 0.012,
}


class EventDetectionError(ValueError):
    """The clip does not contain a detectable block start."""


@dataclass(frozen=True, slots=True)
class _Signals:
    t: FloatArray
    h: float
    direction: int
    trunk: FloatArray  # (N, 2) sagittal


def body_height(seq: PoseSequence) -> float:
    heights = seq.bbox[:, 3] - seq.bbox[:, 1]
    if np.isnan(heights).all():
        raise EventDetectionError("athlete never detected")
    return float(np.nanpercentile(heights, 95))


def _frame_of(seq: PoseSequence, t: float) -> int:
    return int(seq.frame[int(np.argmin(np.abs(seq.t - t)))])


def _event(
    seq: PoseSequence,
    name: EventName,
    t: float,
    dt: float,
    side: str | None = None,
    step: int | None = None,
) -> Event:
    uncertainty = max(dt / 2, EVENT_UNCERTAINTY_S.get(name, dt))
    return Event(
        name=name,
        t=round(float(t), 5),
        frame=_frame_of(seq, t),
        uncertainty_s=round(float(uncertainty), 5),
        side=side,  # type: ignore[arg-type]
        step=step,
    )


ONSET_POWERS = (1.0, 1.5, 2.0)


def onset_fit(t: FloatArray, d: FloatArray, t_lo: float, t_hi: float) -> float:
    """Sub-frame onset ``t0`` of ``d ≈ b + c·max(t - t0, 0)^p`` fitted on samples in [t_lo, t_hi].

    ``d`` is a *signed* displacement (projection on the direction of motion) so that noise
    averages to zero before the onset; ``b`` absorbs any residual offset. The onset shape ``p`` is
    chosen among ``ONSET_POWERS`` by least squares: a centre of mass starts with a constant
    acceleration (p = 2), a foot released from a block can leave with a finite velocity (p ≈ 1).
    """
    sel = (t >= t_lo) & (t <= t_hi) & ~np.isnan(d)
    ts, ds = t[sel], d[sel]
    if ts.size < 4:
        raise EventDetectionError("not enough samples to locate an onset")
    dt = float(np.median(np.diff(t)))
    best_t0, best_res = float(ts[0]), np.inf
    for p in ONSET_POWERS:
        for t0 in np.arange(ts[0], ts[-1], dt / 10):
            basis = np.clip(ts - t0, 0.0, None) ** p
            if not basis.any():
                continue
            design = np.stack([np.ones_like(ts), basis], axis=1)
            (b, c), *_ = np.linalg.lstsq(design, ds, rcond=None)
            if c <= 0:
                continue
            res = float(np.sum((ds - b - c * basis) ** 2))
            if res < best_res:
                best_t0, best_res = float(t0), res
    return best_t0


def projected(p: FloatArray, base: FloatArray, towards: FloatArray) -> FloatArray:
    """Signed displacement of ``p`` (N, 2) from ``base`` along the unit vector base→towards."""
    u = towards - base
    norm = float(np.linalg.norm(u))
    if norm == 0:
        raise EventDetectionError("no displacement to project on")
    out: FloatArray = (p - base) @ (u / norm)
    return out


#: Body points averaged to detect the first movement: everything except the feet, which stay in
#: the blocks at that moment. Averaging ~20 points divides keypoint noise by ~4.5.
_FOOT_PARTS = ("ankle", "heel", "big_toe", "small_toe")


def _signals(seq: PoseSequence, direction: int) -> _Signals:
    names = seq.keypoint_names
    pts = [i for i, n in enumerate(names) if not n.endswith(_FOOT_PARTS)]
    trunk = to_sagittal(np.nanmean(seq.xy[:, pts], axis=1), direction)
    return _Signals(t=seq.t, h=body_height(seq), direction=direction, trunk=trunk)


def _still_window(sig: _Signals, launch: int) -> tuple[int, int, FloatArray, float]:
    """Stillest window before launch → (start, stop, mean position, displacement noise sd)."""
    dt = float(np.median(np.diff(sig.t)))
    w = max(3, round(STILL_WINDOW_S / dt))
    last = launch - round(0.1 / dt)
    best: tuple[float, int] | None = None
    for s in range(0, last - w + 1):
        seg = sig.trunk[s : s + w]
        if np.isnan(seg).any():
            continue
        spread = float(np.linalg.norm(seg - seg.mean(axis=0), axis=1).mean())
        if best is None or spread < best[0]:
            best = (spread, s)
    if best is None:
        raise EventDetectionError("no still set position found before the start")
    s = best[1]
    base = sig.trunk[s : s + w].mean(axis=0)
    noise = float(np.linalg.norm(sig.trunk[s : s + w] - base, axis=1).std()) + 1e-9
    return s, s + w, base, noise


def detect_start(
    seq: PoseSequence, unfiltered: PoseSequence | None = None, video: str | None = None
) -> StartEvents:
    """Detect set position, first movement, foot-offs and the first ``MAX_STEPS`` contacts.

    ``seq`` is lightly low-passed (contact detection differentiates positions). ``unfiltered`` is
    the same clip cleaned *without* low-pass (see ``clean_pose(lowpass=False)``); onsets are
    fitted on it because zero-lag filtering makes onsets appear early. Defaults to ``seq``.
    """
    warnings: list[str] = []
    raw = unfiltered if unfiltered is not None else seq
    direction = running_direction(seq)
    sig = _signals(raw, direction)
    t, h = sig.t, sig.h
    dt = float(np.median(np.diff(t)))

    # --- launch and set position ------------------------------------------------------------
    fwd = sig.trunk[:, 0]
    valid = np.flatnonzero(~np.isnan(fwd))
    if valid.size < 10:
        raise EventDetectionError("athlete detected on too few frames")
    start_ref = float(np.median(fwd[valid[: max(3, round(0.2 / dt))]]))
    launched = np.flatnonzero(fwd - start_ref > LAUNCH_DISPLACEMENT * h)
    if launched.size == 0:
        raise EventDetectionError("the athlete never leaves the set position in this clip")
    launch = int(launched[0])
    s0, s1, base, noise = _still_window(sig, launch)

    disp = np.linalg.norm(sig.trunk - base, axis=1)
    band = max(4 * noise, 0.01 * h)
    set_start_i = s0
    while set_start_i > 0 and not np.isnan(disp[set_start_i - 1]) and disp[set_start_i - 1] < band:
        set_start_i -= 1
    clear = np.flatnonzero((disp > max(8 * noise, 0.03 * h)) & (np.arange(t.size) >= s1))
    if clear.size == 0:
        raise EventDetectionError("no clear movement after the set position")
    t_clear = float(t[clear[0]])
    along = projected(sig.trunk, base, sig.trunk[clear[0]])
    t_move = onset_fit(t, along, max(float(t[s1 - 1]), t_clear - ONSET_FIT_WINDOW_S), t_clear)
    set_end = max(float(t[set_start_i]), t_move)

    events = [
        _event(seq, "set_start", float(t[set_start_i]), dt),
        _event(seq, "first_movement", t_move, dt),
    ]

    # --- feet leaving the blocks -------------------------------------------------------------
    set_frames = np.arange(set_start_i, max(set_start_i + 1, s1))
    lead = front_leg(seq, set_frames.astype(np.int64), direction)
    names = seq.keypoint_names
    foot_off: dict[Side, float] = {}
    for side in Side:
        toe, heel = names.index(f"{side}_big_toe"), names.index(f"{side}_heel")
        foot = to_sagittal((raw.xy[:, toe] + raw.xy[:, heel]) / 2, direction)
        foot_base = np.nanmean(foot[set_frames], axis=0)
        fdisp = np.linalg.norm(foot - foot_base, axis=1)
        moved = np.flatnonzero((fdisp > FOOT_OFF_DISPLACEMENT * h) & (t > t_move))
        if moved.size == 0:
            raise EventDetectionError(f"{side} foot never leaves its block")
        t_moved = float(t[moved[0]])
        falong = projected(foot, foot_base, foot[moved[0]])
        foot_off[side] = onset_fit(t, falong, max(t_move, t_moved - ONSET_FIT_WINDOW_S), t_moved)
    rear = lead.other
    if foot_off[rear] > foot_off[lead]:
        warnings.append("rear foot left after the front foot: check the front-leg detection")
    events += [
        _event(seq, "rear_foot_off", foot_off[rear], dt, side=str(rear)),
        _event(seq, "front_foot_off", foot_off[lead], dt, side=str(lead)),
    ]

    # --- ground contacts ---------------------------------------------------------------------
    contacts = _contacts(seq, direction, h, foot_off)
    if len(contacts) < MAX_STEPS:
        warnings.append(f"only {len(contacts)} ground contacts found (expected {MAX_STEPS})")
    for c in contacts:
        events += [c.touchdown, c.toe_off]

    return StartEvents(
        video=video,
        fps=round(1.0 / dt, 3),
        direction=direction,
        front_leg=str(lead),  # type: ignore[arg-type]
        body_height_px=round(h, 1),
        set_window=(round(float(t[set_start_i]), 5), round(set_end, 5)),
        events=sorted(events, key=lambda e: e.t),
        contacts=contacts,
        warnings=warnings,
    )


def _crossing(t: FloatArray, s: FloatArray, i_below: int, i_above: int, thr: float) -> float:
    """Linear sub-frame time where ``s`` crosses ``thr`` between two adjacent samples."""
    s0, s1 = s[i_above], s[i_below]
    if not np.isfinite(s0) or not np.isfinite(s1) or s0 == s1:
        return float(t[i_below])
    u = (s0 - thr) / (s0 - s1)
    return float(t[i_above] + u * (t[i_below] - t[i_above]))


def _contacts(
    seq: PoseSequence, direction: int, h: float, foot_off: dict[Side, float]
) -> list[Contact]:
    t = seq.t
    dt = float(np.median(np.diff(t)))
    names = seq.keypoint_names
    candidates: list[tuple[Side, int, int, FloatArray]] = []
    for side in Side:
        toe = to_sagittal(seq.xy[:, names.index(f"{side}_big_toe")], direction)
        vel = np.gradient(toe, t, axis=0)
        speed = np.linalg.norm(vel, axis=1) / h
        slow = (speed < STANCE_SPEED) & (t > foot_off[side] + 0.03)
        for a, b in runs(np.nan_to_num(slow, nan=0).astype(bool)):
            if t[b - 1] - t[a] >= MIN_STANCE_S:
                candidates.append((side, a, b, speed))
    if not candidates:
        return []

    # Ground line Y = m·X + q from the toe position at mid-stance of every candidate.
    mids = []
    for side, a, b, _ in candidates:
        toe = to_sagittal(seq.xy[(a + b) // 2, names.index(f"{side}_big_toe")], direction)
        mids.append(toe)
    pts = np.array(mids)
    m, q = np.polyfit(pts[:, 0], pts[:, 1], 1) if len(pts) >= 2 else (0.0, float(pts[0, 1]))

    contacts: list[tuple[float, Side, Event, Event]] = []
    for (side, a, b, speed), mid in zip(candidates, pts, strict=True):
        if abs(mid[1] - (m * mid[0] + q)) > GROUND_TOLERANCE * h:
            continue  # slow but in the air (e.g. top of the swing)
        td = _crossing(t, speed, a, a - 1, STANCE_SPEED) if a > 0 else float(t[a])
        to = _crossing(t, speed, b - 1, b, STANCE_SPEED) if b < t.size else float(t[b - 1])
        contacts.append(
            (
                td,
                side,
                _event(seq, "touchdown", td, dt, side=str(side)),
                _event(seq, "toe_off", to, dt, side=str(side)),
            )
        )
    contacts.sort(key=lambda c: c[0])
    out = []
    for step, (_, side, td_ev, to_ev) in enumerate(contacts[:MAX_STEPS], start=1):
        out.append(
            Contact(
                step=step,
                side=str(side),  # type: ignore[arg-type]
                touchdown=td_ev.model_copy(update={"step": step}),
                toe_off=to_ev.model_copy(update={"step": step}),
            )
        )
    return out
