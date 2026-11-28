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
    seq: PoseSequence, cutoff: float | None = None, min_conf: float = MIN_CONF
) -> tuple[PoseSequence, CleanReport]:
    """Return a filtered copy of ``seq`` and a report of what was changed."""
    fixed, swaps = fix_swaps(seq)
    xy = fixed.xy.copy()
    low = (fixed.conf < min_conf) & ~np.isnan(xy[..., 0])
    xy[low] = np.nan

    body_height = float(np.nanmedian(fixed.bbox[:, 3] - fixed.bbox[:, 1]))
    spike_total = 0
    for k in range(xy.shape[1]):
        spikes = reject_spikes(xy[:, k], SPIKE_THRESHOLD * body_height)
        xy[spikes, k] = np.nan
        spike_total += int(spikes.sum())

    filled_total = 0
    for k in range(xy.shape[1]):
        for dim in range(2):
            xy[:, k, dim], filled = fill_gaps(fixed.t, xy[:, k, dim], MAX_GAP_FRAMES)
            filled_total += int(filled.sum()) if dim == 0 else 0
    gap_filled = replace(fixed, xy=xy)

    automatic = cutoff is None
    if cutoff is None:
        estimated = choose_cutoff(gap_filled)
        cutoff = float(np.clip(estimated, *CUTOFF_BOUNDS)) if estimated else 8.0
        automatic = estimated is not None

    out = xy.copy()
    for k in range(xy.shape[1]):
        for dim in range(2):
            out[:, k, dim] = lowpass_irregular(fixed.t, xy[:, k, dim], cutoff)

    report = CleanReport(
        cutoff_hz=round(cutoff, 2),
        cutoff_automatic=automatic,
        low_conf_points=int(low.sum()),
        spike_points=spike_total,
        filled_points=filled_total,
        side_swaps={r.limb: r.swapped_frames for r in swaps},
    )
    meta = {
        **fixed.meta,
        "cleaning": {
            "min_conf": min_conf,
            "spike_threshold_body_heights": SPIKE_THRESHOLD,
            "max_gap_frames": MAX_GAP_FRAMES,
            "cutoff_hz": report.cutoff_hz,
            "cutoff_automatic": automatic,
            "cutoff_method": "residual autocorrelation (Challis 1999)",
            "filter": "butterworth zero-lag, 4th order effective (Winter 2009)",
        },
    }
    return replace(fixed, xy=out, meta=meta), report
