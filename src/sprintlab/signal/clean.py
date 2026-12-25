"""Turn raw model keypoints into analysis-ready trajectories.

Steps: fix left/right swaps → discard low-confidence points and spikes → fill short gaps → cut-off
(residual autocorrelation, Challis 1999) on the lower-limb trajectories → zero-lag low-pass filter.
The raw sequence is kept separately: contact detection works on less-smoothed signals, because
filtering blunts impacts.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from sprintlab.geometry.sides import fix_swaps
from sprintlab.io.keypoints import PoseSequence
from sprintlab.pose.skeleton import LOWER_LIMB
from sprintlab.signal.filters import (
    MAX_GAP_FRAMES,
    autocorrelation_cutoff,
    fill_gaps,
    lowpass_irregular,
    max_cutoff,
    reject_spikes,
    runs,
    uniform_grid,
)

#: Keypoints below this model confidence are treated as missing (occluded or hallucinated).
MIN_CONF = 0.3
#: A keypoint further than this fraction of body height from its neighbours' median is a spike.
SPIKE_THRESHOLD = 0.15
#: Bounds applied to the automatic cut-off (Hz): guards against degenerate clips.
CUTOFF_BOUNDS = (4.0, 15.0)
#: Shortest gap-free run (s) usable for cut-off selection.
MIN_RUN_S = 1.0


@dataclass(frozen=True, slots=True)
class CleanReport:
    cutoff_hz: float
    cutoff_automatic: bool
    low_conf_points: int
    spike_points: int
    filled_points: int
    short_run_points: int
    side_swaps: dict[str, int]


def choose_cutoff(seq: PoseSequence) -> float | None:
    """Median automatic cut-off over lower-limb coordinates (None if no long enough run)."""
    cutoffs = []
    for name in LOWER_LIMB:
        xy = seq.keypoint(name)
        for dim in range(2):
            x = xy[:, dim]
            valid = ~np.isnan(x)
            segments = [r for r in runs(valid) if seq.t[r[1] - 1] - seq.t[r[0]] >= MIN_RUN_S]
            if not segments:
                continue
            start, stop = max(segments, key=lambda r: r[1] - r[0])
            t, v = seq.t[start:stop], x[start:stop]
            grid, fs = uniform_grid(t)
            cutoffs.append(autocorrelation_cutoff(np.interp(grid, t, v), fs))
    return float(np.median(cutoffs)) if cutoffs else None


def clean_pose(
    seq: PoseSequence,
    cutoff: float | None = None,
    min_conf: float = MIN_CONF,
    lowpass: bool = True,
) -> tuple[PoseSequence, CleanReport]:
    """Return a filtered copy of ``seq`` and a report of what was changed.

    ``lowpass=False`` stops after swap fixing, outlier removal and gap filling: zero-lag filtering
    smears motion onsets symmetrically in time (they appear early), so onset detection uses the
    unfiltered positions.

    Confidence of the output: removed points get 0, gap-filled points inherit the lower confidence
    of the two samples bounding the gap, other points keep the model's confidence.
    """
    fixed, swaps = fix_swaps(seq)
    xy = fixed.xy.copy()
    conf = fixed.conf.copy()
    low = (conf < min_conf) & ~np.isnan(xy[..., 0])
    xy[low] = np.nan

    heights = fixed.bbox[:, 3] - fixed.bbox[:, 1]
    # The athlete crouches for most of a start clip: the median box is far shorter than the body.
    known = heights[~np.isnan(heights)]
    body_height = float(np.percentile(known, 95)) if known.size else float("nan")
    spike_total = 0
    if np.isfinite(body_height):
        for k in range(xy.shape[1]):
            spikes = reject_spikes(fixed.t, xy[:, k], SPIKE_THRESHOLD * body_height)
            xy[spikes, k] = np.nan
            spike_total += int(spikes.sum())

    filled_total = 0
    for k in range(xy.shape[1]):
        filled_any = np.zeros(len(fixed), dtype=bool)
        for dim in range(2):
            xy[:, k, dim], filled = fill_gaps(fixed.t, xy[:, k, dim], MAX_GAP_FRAMES)
            filled_any |= filled
        for a, b in runs(filled_any):
            conf[a:b, k] = min(conf[a - 1, k], conf[b, k])
        filled_total += int(filled_any.sum())
    gap_filled = replace(fixed, xy=xy)

    fs = 1.0 / float(np.median(np.diff(fixed.t))) if len(fixed) > 1 else 60.0
    ceiling = min(CUTOFF_BOUNDS[1], max_cutoff(fs))
    automatic = cutoff is None
    if cutoff is None:
        estimated = choose_cutoff(gap_filled)
        cutoff = estimated if estimated is not None else 8.0
        automatic = estimated is not None
    cutoff = float(np.clip(cutoff, CUTOFF_BOUNDS[0], ceiling))  # the value actually applied

    out = xy.copy()
    if lowpass:
        for k in range(xy.shape[1]):
            for dim in range(2):
                out[:, k, dim] = lowpass_irregular(fixed.t, xy[:, k, dim], cutoff)
    too_short = ~np.isnan(xy[..., 0]) & np.isnan(out[..., 0])
    conf[np.isnan(out[..., 0])] = 0.0

    report = CleanReport(
        cutoff_hz=round(cutoff, 2),
        cutoff_automatic=automatic,
        low_conf_points=int(low.sum()),
        spike_points=spike_total,
        filled_points=filled_total,
        short_run_points=int(too_short.sum()),
        side_swaps={r.limb: r.swapped_frames for r in swaps},
    )
    meta = {
        **fixed.meta,
        "cleaning": {
            "min_conf": min_conf,
            "spike_threshold_body_heights": SPIKE_THRESHOLD,
            "max_gap_frames": MAX_GAP_FRAMES,
            "lowpass": lowpass,
            "cutoff_hz": report.cutoff_hz,
            "cutoff_automatic": automatic,
            "cutoff_method": "residual autocorrelation (Challis 1999)",
            "filter": "butterworth zero-lag, 4th order effective (Winter 2009)",
            "filled_conf": "min of the two samples bounding the gap",
        },
    }
    return replace(fixed, xy=out, conf=conf, meta=meta), report
