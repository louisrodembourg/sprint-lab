"""Detect the events of a block start from cleaned keypoints.

All thresholds are expressed in **body heights** (h) so they do not depend on camera distance. The
body height is estimated from the chain of segment lengths ankle→knee→hip→neck→head (robust to the
crouched posture that dominates a start clip), corrected for ankle height (0.039 h, Winter 2009).

- **Launch**: anchored on the sprint (the hips' fastest sustained forward motion), not on the
  clip's first frames: the search starts after the hips were last away from the still set that
  precedes the sprint (standing, walking to the line, kneeling) (ADR 0018).
- **Set position**: the stillest 0.3 s window before the athlete clearly launches, extended while
  the body stays within its noise band. Body motion is the mean of *per-keypoint* displacements
  (each point relative to its own reference), so a keypoint that drops out does not shift it.
- **Onsets** (first movement, rear/front foot leaving the block): signed displacement along the
  direction of motion is fitted by ``b + c·(t - t0)^p`` (broken stick, ``p`` ∈ {1, 1.5, 2}) on
  unfiltered positions: far less biased than a threshold crossing on a slowly rising signal.
- **Contacts**: the toe is (almost) still and on the ground. The ground line is a robust fit of the
  lowest toe position of each candidate stance; touchdown / toe-off are genuine sub-frame
  crossings of the toe speed threshold. Contacts start with the foot that left its block first and
  must alternate sides; a missing contact stops the numbering with a warning instead of silently
  shifting later steps.

Validated against synthetic starts with known event times, including dropouts, heel lift, raised
block pedals and a hidden far-side contact (tests/events, docs/benchmarks/events-synthetic.md).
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

LAUNCH_DISPLACEMENT = 0.25  # h: the hips have clearly left the set position
#: Hip speeds for the sprint anchor are measured over this lag (s): keypoint noise does not shrink
#: with fps, and over 0.1 s the jitter of a 150 px athlete (3 px) already reads ~0.45 h/s.
SPEED_LAG_S = 0.25
#: The start is the hips' fastest forward motion; slower than this (h/s) there is no sprint to
#: anchor on (walking ~0.6-0.8 h/s, the first steps of a start exceed 2 h/s) and the whole clip is
#: searched, as before ADR 0018 (e.g. a slow motion whose capture rate is unknown).
SPRINT_SPEED_H = 1.0
#: Hips slower than this (h/s) are still (set position).
STILL_SPEED_H = 0.2
#: Hips further than this (h) from the set position: the athlete is elsewhere (standing, walking
#: in, kneeling); in the set and its first movement they stay within a few hundredths of h. On four
#: real starts the kneeling hips are 0.11-0.14 h below the set; any value from 0.06 to 0.12 finds
#: the same set in every cut and frame rate of the two filmed at 240 fps (ADR 0022).
SETTLED_DISTANCE = 0.10
#: A sprint, a still set or a stay elsewhere lasts at least this long (s): a detection spike or a
#: jump to another person moves the hips for at most a few frames.
MIN_RUN_S = 0.15
STILL_WINDOW_S = 0.3
ONSET_FIT_WINDOW_S = 0.35  # samples used before the clear-displacement crossing
#: h: the toe has clearly left its block. Above the drift of the toe point while the shoe is loaded
#: and rolls on its tip, before it leaves (0.02-0.05 h on real 240 fps starts, ADR 0021).
FOOT_OFF_DISPLACEMENT = 0.15
FOOT_ONSET_DISPLACEMENT = 0.06  # h: same, for the onset fit used when the toe is never fast
STANCE_SPEED = 1.0  # h/s: toe speed below this = foot on the ground (blocks and contacts)
MIN_STANCE_S = 0.06
MERGE_GAP_FRAMES = 2  # same-side stance runs split by a noisy sample are merged
GROUND_TOLERANCE = 0.06  # h: lowest toe height above the ground line during stance
BLOCK_EXCLUSION = 0.10  # h: a "stance" this close to the toe's block position is the block
ANKLE_HEIGHT = 0.039  # fraction of stature (Winter 2009, anthropometric segment proportions)
MAX_STEPS = 4

#: ± uncertainty per event (s) = |bias| + sd of the synthetic benchmark, by frame rate
#: (``sprintlab bench-events``, docs/benchmarks/events-synthetic.md); never less than half a frame.
#: Lower bounds: real-video errors will be measured against hand-labelled events. Values that the
#: benchmark would now lower (30 fps contacts, ADR 0020) are kept until then.
EVENT_UNCERTAINTY_S: dict[int, dict[str, float]] = {
    60: {
        "set_start": 0.05,
        "first_movement": 0.020,
        "rear_foot_off": 0.010,
        "front_foot_off": 0.012,
        "touchdown": 0.003,
        "toe_off": 0.012,
    },
    30: {
        "set_start": 0.08,
        "first_movement": 0.021,
        "rear_foot_off": 0.021,
        "front_foot_off": 0.025,
        "touchdown": 0.016,
        "toe_off": 0.028,
    },
}

_FOOT_PARTS = ("ankle", "heel", "big_toe", "small_toe")
_CHAIN = (("ankle", "knee"), ("knee", "hip"), ("hip", "shoulder"))


class EventDetectionError(ValueError):
    """The clip does not contain a detectable block start."""


def body_height(seq: PoseSequence) -> tuple[float, str]:
    """Stature in pixels and the method used.

    Segment chain ankle→knee→hip→shoulder (longest of the two sides, median over the clip) plus
    shoulder→head-top, divided by (1 - ankle height). Falls back to the 95th percentile of the box
    height, which under-estimates stature when the athlete stays crouched.
    """
    names = seq.keypoint_names

    def seg(a: str, b: str) -> float:
        lengths = []
        for side in ("left", "right"):
            pa, pb = seq.keypoint(f"{side}_{a}"), seq.keypoint(f"{side}_{b}")
            lengths.append(np.linalg.norm(pa - pb, axis=1))
        per_frame = np.fmax(lengths[0], lengths[1])
        return float(np.nanmedian(per_frame)) if (~np.isnan(per_frame)).any() else float("nan")

    chain = [seg(a, b) for a, b in _CHAIN]
    if "neck" in names and "head" in names:
        neck, head = seq.keypoint("neck"), seq.keypoint("head")
        head_len = np.linalg.norm(head - neck, axis=1)
        chain.append(float(np.nanmedian(head_len)) if (~np.isnan(head_len)).any() else np.nan)
    if all(np.isfinite(chain)):
        return float(sum(chain) / (1 - ANKLE_HEIGHT)), "segment chain"
    heights = seq.bbox[:, 3] - seq.bbox[:, 1]
    if np.isnan(heights).all():
        raise EventDetectionError("athlete never detected")
    return float(np.nanpercentile(heights, 95)), "bounding box (fallback)"


def _uncertainty(name: str, dt: float) -> float:
    fps = min(EVENT_UNCERTAINTY_S, key=lambda f: abs(f - 1.0 / dt))
    return max(dt / 2, EVENT_UNCERTAINTY_S[fps].get(name, dt))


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
    return Event(
        name=name,
        t=round(float(t), 5),
        frame=_frame_of(seq, t),
        uncertainty_s=round(_uncertainty(name, dt), 5),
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
    best_t0, best_res = None, np.inf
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
    if best_t0 is None:
        raise EventDetectionError("no increasing displacement to locate an onset")
    return best_t0


def projected(p: FloatArray, base: FloatArray, towards: FloatArray) -> FloatArray:
    """Signed displacement of ``p`` (N, 2) from ``base`` along the unit vector base→towards."""
    u = towards - base
    norm = float(np.linalg.norm(u))
    if norm == 0:
        raise EventDetectionError("no displacement to project on")
    out: FloatArray = (p - base) @ (u / norm)
    return out


@dataclass(frozen=True, slots=True)
class _Body:
    """Mean per-keypoint displacement (N, 2, sagittal) of all non-foot points from references."""

    motion: FloatArray


def _body_motion(seq: PoseSequence, direction: int, ref_frames: npt.NDArray[np.int64]) -> _Body:
    names = seq.keypoint_names
    idx = [i for i, n in enumerate(names) if not n.endswith(_FOOT_PARTS)]
    pts = to_sagittal(seq.xy[:, idx], direction)  # (N, K, 2)
    ref = np.nanmedian(pts[ref_frames], axis=0)  # (K, 2), NaN for never-seen points
    usable = ~np.isnan(ref[:, 0])
    if not usable.any():
        raise EventDetectionError("no body keypoint visible in the set position")
    disp = pts[:, usable] - ref[usable]
    with np.errstate(all="ignore"):
        motion = np.nanmean(disp, axis=1)
    return _Body(motion=motion)


def _foot_point(seq: PoseSequence, side: Side, direction: int) -> FloatArray:
    """Toe point (mean of big and small toe): the heel lifts during the push, the toe does not."""
    big, small = seq.keypoint(f"{side}_big_toe"), seq.keypoint(f"{side}_small_toe")
    with np.errstate(all="ignore"):
        toe = np.where(np.isnan(small), big, (big + small) / 2)
    return to_sagittal(toe, direction)


def _hip_speeds(t: FloatArray, hips: FloatArray) -> tuple[FloatArray, FloatArray]:
    """Forward and 2D hip speed (sagittal units / s) over ``SPEED_LAG_S``, NaN where unknown.

    The speed at ``i`` measures the displacement over ``[i, i + lag]``.
    """
    dt = float(np.median(np.diff(t)))
    lag = max(1, round(SPEED_LAG_S / dt))
    fwd = np.full(t.size, np.nan)
    both = np.full(t.size, np.nan)
    if t.size > lag:
        d = hips[lag:] - hips[:-lag]
        span = t[lag:] - t[:-lag]
        fwd[:-lag] = d[:, 0] / span
        both[:-lag] = np.hypot(d[:, 0], d[:, 1]) / span
    return fwd, both


def _sustained(mask: npt.NDArray[np.bool_], min_frames: int) -> list[tuple[int, int]]:
    """``[start, stop)`` runs of ``mask`` lasting at least ``min_frames`` (spikes are ignored)."""
    return [(a, b) for a, b in runs(mask) if b - a >= min_frames]


@dataclass(frozen=True)
class _Region:
    """Where the set position and the launch are searched (ADR 0018)."""

    start: int  # first frame of the search
    still: npt.NDArray[np.int64]  # the still run before the sprint (launch reference); may be empty
    warning: str | None = None


def _settled_region(t: FloatArray, hips: FloatArray, h: float) -> _Region:
    """The stretch in which the athlete settles into the set and starts.

    Anchored on the **sprint**, not on the clip's first frames: the athlete may stand, walk to
    the line and kneel before the set (ADR 0018). ``hips`` are the *cleaned* mid-hip positions.
    Sprint = the fastest *sustained* forward run (≥ ``MIN_RUN_S`` above ``SPRINT_SPEED_H``); the
    set = the last sustained still run before it. The search starts after the last sustained
    stretch where the hips were more than ``SETTLED_DISTANCE`` away from the set (standing,
    walking, kneeling): distances, unlike speeds, do not depend on how fast the athlete walks
    in or on keypoint jitter. Without a sprint or a still set the whole clip is searched.
    """
    fwd, speed = _hip_speeds(t, hips)
    dt = float(np.median(np.diff(t)))
    min_run = max(2, round(MIN_RUN_S / dt))
    none = np.zeros(0, dtype=np.int64)
    sprints = _sustained(np.nan_to_num(fwd) > SPRINT_SPEED_H * h, min_run)
    if not sprints:
        return _Region(
            0, none, "no sprint found: the start was searched from the clip's first frames"
        )
    a, _b = max(sprints, key=lambda r: float(np.median(fwd[r[0] : r[1]])))
    with np.errstate(invalid="ignore"):
        stills = _sustained(speed[:a] < STILL_SPEED_H * h, min_run)
    if not stills:
        return _Region(0, none, "no still set position before the sprint: searched the clip")
    s0, s1 = stills[-1]
    still = np.arange(s0, s1, dtype=np.int64)
    ref = np.nanmedian(hips[still], axis=0)
    with np.errstate(invalid="ignore"):
        away = np.linalg.norm(hips[:s0] - ref, axis=1) > SETTLED_DISTANCE * h
    elsewhere = _sustained(away, min_run)
    if not elsewhere:  # the clip begins in the set: unchanged (ADR 0006)
        return _Region(0, still)
    return _Region(elsewhere[-1][1], still)


def detect_start(
    seq: PoseSequence, unfiltered: PoseSequence | None = None, video: str | None = None
) -> StartEvents:
    """Detect set position, first movement, foot-offs and the first ``MAX_STEPS`` contacts.

    ``seq`` is lightly low-passed (contact detection differentiates positions). ``unfiltered`` is
    the same clip cleaned *without* low-pass (``clean_pose(lowpass=False)``); onsets are fitted on
    it because zero-lag filtering makes onsets appear early. Defaults to ``seq``.
    """
    try:
        return _detect(seq, unfiltered if unfiltered is not None else seq, video)
    except EventDetectionError:
        raise
    except ValueError as exc:  # orientation helpers: no direction, ankle never visible...
        raise EventDetectionError(str(exc)) from exc


def _detect(seq: PoseSequence, raw: PoseSequence, video: str | None) -> StartEvents:
    warnings: list[str] = []
    direction = running_direction(seq)
    h, h_method = body_height(seq)
    if h_method != "segment chain":
        warnings.append("body height from bounding box: thresholds less reliable")
    t = seq.t
    dt = float(np.median(np.diff(t)))
    n = t.size

    # --- launch: the hips clearly leave the set position --------------------------------------
    with np.errstate(all="ignore"):
        hips_xy = to_sagittal(
            np.nanmean(np.stack([raw.keypoint("left_hip"), raw.keypoint("right_hip")]), axis=0),
            direction,
        )
    hips = hips_xy[:, 0]
    valid = np.flatnonzero(~np.isnan(hips))
    if valid.size < 10:
        raise EventDetectionError("athlete detected on too few frames")
    with np.errstate(all="ignore"):
        clean_hips = to_sagittal(
            np.nanmean(np.stack([seq.keypoint("left_hip"), seq.keypoint("right_hip")]), axis=0),
            direction,
        )
    found = _settled_region(t, clean_hips, h)
    region = found.start
    if found.warning is not None:
        warnings.append(found.warning)
    in_region = valid[valid >= region]
    ref_frames = np.intersect1d(found.still, valid)
    if region > 0 and ref_frames.size:  # hips at rest in the set, not kneeling or standing up
        start_ref = float(np.median(hips[ref_frames]))
    else:  # clip that begins in the set: unchanged (ADR 0006)
        start_ref = float(np.median(hips[in_region[: max(3, round(0.2 / dt))]]))
    launched = np.flatnonzero(
        (hips - start_ref > LAUNCH_DISPLACEMENT * h) & (np.arange(n) >= region)
    )
    if launched.size == 0:
        raise EventDetectionError("the athlete never leaves the set position in this clip")
    launch = int(launched[0])
    w = max(3, round(STILL_WINDOW_S / dt))
    if region > 0 and launch - round(0.1 / dt) - w < region:
        # Too short a hold after the last movement to find a still window: search the clip.
        warnings.append("set position too short after the last movement: searched the clip")
        region = 0
        in_region = valid
        start_ref = float(np.median(hips[in_region[: max(3, round(0.2 / dt))]]))
        launched = np.flatnonzero(hips - start_ref > LAUNCH_DISPLACEMENT * h)
        if launched.size == 0:
            raise EventDetectionError("the athlete never leaves the set position in this clip")
        launch = int(launched[0])

    # --- set position: stillest window of whole-body motion before launch ---------------------
    pre = np.arange(region, max(region + 1, launch - round(0.3 / dt)), dtype=np.int64)
    body = _body_motion(raw, direction, pre).motion
    best: tuple[float, int] | None = None
    for s in range(region, launch - round(0.1 / dt) - w + 1):
        seg = body[s : s + w]
        if np.isnan(seg).any():
            continue
        spread = float(np.linalg.norm(seg - seg.mean(axis=0), axis=1).mean())
        if best is None or spread < best[0]:
            best = (spread, s)
    if best is None:
        raise EventDetectionError("no still set position found before the start")
    s0, s1 = best[1], best[1] + w
    base = body[s0:s1].mean(axis=0)
    noise = float(np.linalg.norm(body[s0:s1] - base, axis=1).std()) + 1e-9
    disp = np.linalg.norm(body - base, axis=1)
    band = max(4 * noise, 0.01 * h)
    set_start_i = s0
    while (
        set_start_i > region and np.isfinite(disp[set_start_i - 1]) and disp[set_start_i - 1] < band
    ):
        set_start_i -= 1
    clear = np.flatnonzero((disp > max(8 * noise, 0.03 * h)) & (np.arange(n) >= s0))
    if clear.size == 0:
        raise EventDetectionError("no clear movement after the set position")
    t_clear = float(t[clear[0]])
    along = projected(body, base, body[clear[0]])
    # The fit window starts before the still window if needed: the stillest window can end a
    # few frames after a sub-noise onset.
    t_move = onset_fit(t, along, max(float(t[set_start_i]), t_clear - ONSET_FIT_WINDOW_S), t_clear)
    set_end = max(float(t[set_start_i]), t_move)

    events = [
        _event(seq, "set_start", float(t[set_start_i]), dt),
        _event(seq, "first_movement", t_move, dt),
    ]

    # --- feet leaving the blocks (toe, not heel: the heel lifts during the push) ---------------
    set_frames = np.arange(set_start_i, max(set_start_i + 1, s1), dtype=np.int64)
    lead = front_leg(seq, set_frames, direction)
    foot_off: dict[Side, float] = {}
    block_x: dict[Side, float] = {}
    for side in Side:
        toe = _foot_point(seq, side, direction)
        toe_base = np.nanmedian(toe[set_frames], axis=0)
        if np.isnan(toe_base).any():
            raise EventDetectionError(f"{side} toe not visible in the set position")
        block_x[side] = float(toe_base[0])
        tdisp = np.linalg.norm(toe - toe_base, axis=1)
        moved = np.flatnonzero((tdisp > FOOT_OFF_DISPLACEMENT * h) & (t > t_move))
        if moved.size == 0:
            raise EventDetectionError(f"{side} foot never leaves its block")
        off = _foot_off(t, _toe_speed(toe, t, h), int(moved[0]), t_move)
        if off is None:  # a slow motion of unknown capture rate never reaches the speed threshold
            off = _foot_onset(t, _foot_point(raw, side, direction), set_frames, h, t_move)
            warnings.append(
                f"{side} foot-off located by its first movement (toe never fast enough): "
                "possibly early, push times not reliable"
            )
        foot_off[side] = off
    rear = lead.other
    if foot_off[rear] > foot_off[lead]:
        warnings.append("rear foot left after the front foot: check the front-leg detection")
    events += [
        _event(seq, "rear_foot_off", foot_off[rear], dt, side=str(rear)),
        _event(seq, "front_foot_off", foot_off[lead], dt, side=str(lead)),
    ]

    # --- ground contacts ---------------------------------------------------------------------
    contacts, contact_warnings = _contacts(seq, direction, h, foot_off, block_x)
    warnings += contact_warnings
    for c in contacts:
        events += [c.touchdown, c.toe_off]

    return StartEvents(
        video=video,
        fps=round(1.0 / dt, 3),
        direction=direction,
        front_leg=str(lead),  # type: ignore[arg-type]
        body_height_px=round(h, 1),
        body_height_method=h_method,
        set_window=(round(float(t[set_start_i]), 5), round(set_end, 5)),
        events=sorted(events, key=lambda e: e.t),
        contacts=contacts,
        warnings=warnings,
    )


def _crossing(t: FloatArray, s: FloatArray, i_from: int, i_to: int, thr: float) -> float | None:
    """Sub-frame time where ``s`` crosses ``thr`` between adjacent samples, or None if it does not.

    Only genuine crossings are interpolated (never extrapolated outside the two samples).
    """
    a, b = s[i_from], s[i_to]
    if not (np.isfinite(a) and np.isfinite(b)) or (a - thr) * (b - thr) > 0 or a == b:
        return None
    u = (a - thr) / (a - b)
    return float(t[i_from] + u * (t[i_to] - t[i_from]))


def _toe_speed(toe: FloatArray, t: FloatArray, h: float) -> FloatArray:
    speed: FloatArray = np.linalg.norm(np.gradient(toe, t, axis=0), axis=1) / h
    return speed


def _foot_off(t: FloatArray, speed: FloatArray, i_moved: int, t_move: float) -> float | None:
    """Last time before ``i_moved`` (toe clearly away) where the toe speed rises above
    ``STANCE_SPEED``: the same rule as the toe-off of a ground contact. None if there is none.

    The onset of the toe's displacement is *not* the foot-off: the toe point drifts while the shoe
    is still on the ground (ADR 0021).
    """
    for i in range(i_moved, 0, -1):
        if t[i] <= t_move:
            break
        if speed[i - 1] < STANCE_SPEED <= speed[i]:
            return _crossing(t, speed, i - 1, i, STANCE_SPEED)
    return None


def _foot_onset(
    t: FloatArray, toe: FloatArray, set_frames: npt.NDArray[np.int64], h: float, t_move: float
) -> float:
    """First movement of the (unfiltered) toe point: the fallback of ``_foot_off``."""
    base = np.nanmedian(toe[set_frames], axis=0)
    away = np.linalg.norm(toe - base, axis=1) > FOOT_ONSET_DISPLACEMENT * h
    first = int(np.flatnonzero(away & (t > t_move))[0])
    along = projected(toe, base, toe[first])
    return onset_fit(t, along, max(t_move, float(t[first]) - ONSET_FIT_WINDOW_S), float(t[first]))


@dataclass(frozen=True, slots=True)
class _Stance:
    side: Side
    a: int
    b: int
    td: float
    to: float
    low: FloatArray  # lowest toe position (sagittal X, Y) during the stance


def _ground_line(points: FloatArray, tol: float) -> tuple[float, float]:
    """Robust line Y = m·X + q through the stance points (sagittal, Y up).

    With fewer than 3 points, a horizontal line at the lowest point. Otherwise least squares with
    iterative removal of the largest residual above ``tol`` (an airborne "stance" is high).
    """
    if points.shape[0] < 3:
        return 0.0, float(points[:, 1].min())
    keep = np.ones(points.shape[0], dtype=bool)
    while keep.sum() >= 3:
        m, q = np.polyfit(points[keep, 0], points[keep, 1], 1)
        res = np.abs(points[:, 1] - (m * points[:, 0] + q))
        worst = int(np.argmax(np.where(keep, res, -np.inf)))
        if res[worst] <= tol:
            return float(m), float(q)
        keep[worst] = False
    low = points[keep]
    return 0.0, float(low[:, 1].min())


def _contacts(
    seq: PoseSequence,
    direction: int,
    h: float,
    foot_off: dict[Side, float],
    block_x: dict[Side, float],
) -> tuple[list[Contact], list[str]]:
    t = seq.t
    dt = float(np.median(np.diff(t)))
    stances: list[_Stance] = []
    for side in Side:
        toe = _foot_point(seq, side, direction)
        speed = _toe_speed(toe, t, h)
        slow = np.nan_to_num(speed < STANCE_SPEED, nan=0).astype(bool) & (t > foot_off[side])
        merged: list[list[int]] = []
        for a, b in runs(slow):
            if merged and a - merged[-1][1] <= MERGE_GAP_FRAMES:
                merged[-1][1] = b  # same stance split by one noisy speed sample
            else:
                merged.append([a, b])
        for a, b in merged:
            if t[b - 1] - t[a] < MIN_STANCE_S or a == 0 or b >= t.size:
                continue
            td = _crossing(t, speed, a - 1, a, STANCE_SPEED)
            to = _crossing(t, speed, b - 1, b, STANCE_SPEED)
            if td is None or to is None:
                continue  # the run starts/ends at a mask edge, not at a real speed crossing
            seg = toe[a:b]
            low = seg[int(np.nanargmin(seg[:, 1]))]
            if abs(low[0] - block_x[side]) < BLOCK_EXCLUSION * h:
                continue  # still on (or right above) its block
            stances.append(_Stance(side, a, b, td, to, low))
    if not stances:
        return [], ["no ground contact found after the block exit"]

    m, q = _ground_line(np.array([s.low for s in stances]), GROUND_TOLERANCE * h)
    on_ground = [s for s in stances if s.low[1] - (m * s.low[0] + q) <= GROUND_TOLERANCE * h]
    on_ground.sort(key=lambda s: s.td)

    warnings: list[str] = []
    contacts: list[Contact] = []
    # The foot that leaves its block first swings through and lands first. If the first stance found
    # is the other foot's, step 1 was missed: numbering from there would shift every later step.
    first = min(foot_off, key=lambda side: foot_off[side])
    if on_ground and on_ground[0].side != first:
        return [], [f"contact of step 1 ({first} foot) not detected: steps not numbered"]
    for s in on_ground:
        if len(contacts) == MAX_STEPS:
            break
        if contacts:
            prev = contacts[-1]
            if s.side == prev.side:
                warnings.append(
                    f"contact of step {len(contacts) + 1} not detected (far-side foot hidden?): "
                    "numbering stopped there"
                )
                break
            if s.td < prev.toe_off.t:
                warnings.append(f"overlapping contacts at step {len(contacts) + 1}: stopped")
                break
        step = len(contacts) + 1
        contacts.append(
            Contact(
                step=step,
                side=str(s.side),  # type: ignore[arg-type]
                touchdown=_event(seq, "touchdown", s.td, dt, side=str(s.side), step=step),
                toe_off=_event(seq, "toe_off", s.to, dt, side=str(s.side), step=step),
            )
        )
    if len(contacts) < MAX_STEPS and not warnings:
        warnings.append(f"only {len(contacts)} ground contacts found (expected {MAX_STEPS})")
    return contacts, warnings
