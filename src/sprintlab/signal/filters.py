"""Gap filling and low-pass filtering of 1D trajectories sampled at (possibly irregular) times.

Conventions:
- zero-lag 4th-order Butterworth (2nd order applied forward and backward, ``sosfiltfilt``), with the
  double-pass cut-off correction of Winter (*Biomechanics and Motor Control of Human Movement*,
  4th ed., 2009, ch. 3);
- cut-off chosen automatically by the **residual autocorrelation** method (Challis, J. Appl.
  Biomech. 1999;15:303-317): the cut-off whose residual (raw - filtered) is closest to white noise.
  Winter's residual analysis is kept for reference; on synthetic gait-like signals it
  under-estimated the cut-off and did worse than no filtering on average (ADR 0005).

Phone videos have variable frame rates, so filters run on a uniform resampling of the trajectory and
the result is interpolated back to the original timestamps.

Zero-lag filtering has edge transients over the first/last ~0.5 s when the signal moves a lot there;
sprint-start clips begin in the (still) set position, so the start of the analysis is unaffected.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
from scipy.interpolate import PchipInterpolator
from scipy.signal import butter, sosfiltfilt

FloatArray = npt.NDArray[np.float64]
BoolArray = npt.NDArray[np.bool_]

#: Gaps longer than this (frames) are left as NaN: interpolating them would invent motion.
MAX_GAP_FRAMES = 5
#: Longest keypoint jump treated as a spike (s): 3 frames at 60 fps, 2 at 30 fps.
MAX_SPIKE_S = 0.055
#: The valid samples on both sides of a spike are at most this far apart (s).
MAX_FLANK_S = 0.15
#: ... and a jump exceeds this many noise standard deviations of the trajectory itself.
SPIKE_NOISE_SDS = 5.0
#: Search range for the residual analysis (Hz); sprint kinematics are usually filtered at 6-15 Hz.
CUTOFF_RANGE = (2.0, 20.0)


def runs(mask: BoolArray) -> list[tuple[int, int]]:
    """``[start, stop)`` index ranges of consecutive ``True`` values."""
    padded = np.concatenate([[False], mask, [False]])
    edges = np.flatnonzero(np.diff(padded.astype(np.int8)))
    return [(int(a), int(b)) for a, b in zip(edges[::2], edges[1::2], strict=True)]


def fill_gaps(
    t: FloatArray, x: FloatArray, max_gap: int = MAX_GAP_FRAMES
) -> tuple[FloatArray, BoolArray]:
    """Fill interior NaN runs of at most ``max_gap`` samples with a shape-preserving spline.

    PCHIP is used instead of a cubic spline because it never overshoots: a filled ankle cannot dip
    below the ground between two valid samples. Returns the filled signal and the mask of filled
    samples. Leading/trailing gaps and longer gaps stay NaN.
    """
    out = x.astype(np.float64).copy()
    valid = ~np.isnan(out)
    filled = np.zeros_like(valid)
    if valid.sum() < 2:
        return out, filled
    interp = PchipInterpolator(t[valid], out[valid], extrapolate=False)
    for start, stop in runs(~valid):
        if start == 0 or stop == len(out) or stop - start > max_gap:
            continue
        out[start:stop] = interp(t[start:stop])
        filled[start:stop] = True
    return out, filled


def _noise_sd(xy: FloatArray) -> float:
    """Per-axis noise sd of an (N, 2) trajectory, from its second differences (median: robust to
    spikes and to the frames where the point accelerates)."""
    second = np.diff(xy, n=2, axis=0)
    return float(np.median(np.abs(second)) / (0.6745 * np.sqrt(6.0))) if second.size else 0.0


def reject_spikes(t: FloatArray, xy: FloatArray, threshold: float) -> BoolArray:
    """Outlier test on an (N, 2) trajectory: does it jump away *and come back*?

    A spike is a run of at most ``MAX_SPIKE_S`` whose every sample lies further than ``threshold``
    pixels from the straight line (in time) between the two valid samples flanking the run. A toe
    swinging forward and stopping on the ground moves just as fast but does not come back, so it
    stays close to that line, at 30 fps as at 60 (ADR 0020).

    The largest deviation is removed first and the test repeated: next to a spike, a genuine sample
    also looks displaced, but by half as much. Runs without a valid sample on each side within
    ``MAX_FLANK_S`` (clip edges, long gaps) are not tested. On a very noisy trajectory the threshold
    rises to ``SPIKE_NOISE_SDS`` noise standard deviations, so that jitter is not taken for spikes.
    """
    spikes = np.zeros(xy.shape[0], dtype=bool)
    valid = np.flatnonzero(~np.isnan(xy[:, 0]))
    if valid.size < 3:
        return spikes
    dt = float(np.median(np.diff(t)))
    longest = max(1, round(MAX_SPIKE_S / dt))
    threshold = max(threshold, SPIKE_NOISE_SDS * _noise_sd(xy[valid]))
    while True:
        tv, pv = t[valid], xy[valid]
        best, worst = threshold, None
        for length in range(1, min(longest, valid.size - 2) + 1):
            a, b = np.arange(valid.size - length - 1), np.arange(length + 1, valid.size)
            span = tv[b] - tv[a]
            smallest = np.full(a.size, np.inf)
            for k in range(1, length + 1):
                u = ((tv[a + k] - tv[a]) / span)[:, None]
                line = pv[a] + u * (pv[b] - pv[a])
                smallest = np.minimum(smallest, np.linalg.norm(pv[a + k] - line, axis=1))
            smallest[span > MAX_FLANK_S + 1e-9] = 0.0
            top = int(np.argmax(smallest))
            if smallest[top] > best:
                best, worst = float(smallest[top]), (top + 1, top + 1 + length)
        if worst is None:
            return spikes
        spikes[valid[worst[0] : worst[1]]] = True
        valid = np.delete(valid, np.arange(*worst))
        if valid.size < 3:
            return spikes


def uniform_grid(t: FloatArray) -> tuple[FloatArray, float]:
    """Regular time grid covering ``t`` at its median sampling rate; returns (grid, fs)."""
    dt = float(np.median(np.diff(t)))
    n = round((t[-1] - t[0]) / dt) + 1
    return t[0] + dt * np.arange(n), 1.0 / dt


def _correction(order: int = 2) -> float:
    """Winter's cut-off correction for a double-pass Butterworth of ``order`` per pass."""
    return float((2 ** (1 / 2) - 1) ** (1 / (2 * order)))


def max_cutoff(fs: float, order: int = 2) -> float:
    """Highest cut-off that can actually be applied at sampling rate ``fs`` (Hz)."""
    return 0.99 * _correction(order) * fs / 2


def butter_lowpass(x: FloatArray, fs: float, cutoff: float, order: int = 2) -> FloatArray:
    """Zero-lag Butterworth: ``order`` per pass, applied twice (effective order ``2*order``).

    The cut-off is corrected for the double pass (Winter 2009, eq. 3.5) so that the -3 dB point of
    the combined filter is at ``cutoff``. NaN segments are filtered independently; segments too
    short for the filter's padding are set to NaN (an unfiltered piece would be noise-dominated,
    especially once differentiated). ``cutoff`` must not exceed ``max_cutoff(fs)``.
    """
    if cutoff > max_cutoff(fs, order) * (1 + 1e-9):
        raise ValueError(
            f"cut-off {cutoff:.2f} Hz exceeds {max_cutoff(fs, order):.2f} Hz at {fs} Hz"
        )
    wn = cutoff / _correction(order) / (fs / 2)
    sos = np.asarray(butter(order, wn, output="sos"), dtype=np.float64)
    out = np.full_like(x, np.nan, dtype=np.float64)
    pad = 3 * (2 * sos.shape[0] + 1)  # sosfiltfilt's default padding
    for start, stop in runs(~np.isnan(x)):
        seg = x[start:stop]
        if seg.size > pad:
            out[start:stop] = sosfiltfilt(sos, seg)
    return out


def lowpass_irregular(t: FloatArray, x: FloatArray, cutoff: float) -> FloatArray:
    """Low-pass a signal sampled at irregular times, one valid run at a time.

    Each run of valid samples is resampled on its own uniform grid (at the clip's median rate),
    filtered, and interpolated back onto its own timestamps, so nothing is ever interpolated
    across a gap. Runs too short to filter become NaN.
    """
    out = np.full_like(x, np.nan, dtype=np.float64)
    if t.size < 2:
        return out
    dt = float(np.median(np.diff(t)))
    fs = 1.0 / dt
    for start, stop in runs(~np.isnan(x)):
        if stop - start < 2:
            continue
        tr, xr = t[start:stop], x[start:stop]
        # Ends exactly on the last sample: a grid of step dt can stop one frame short of it when the
        # timestamps are rounded to the millisecond, which froze the last position of the run.
        grid = np.linspace(tr[0], tr[-1], round((tr[-1] - tr[0]) / dt) + 1)
        filtered = butter_lowpass(np.interp(grid, tr, xr), fs, cutoff)
        if np.isnan(filtered).any():
            continue  # run too short for the filter
        out[start:stop] = np.interp(tr, grid, filtered)
    return out


@dataclass(frozen=True, slots=True)
class ResidualAnalysis:
    cutoffs: FloatArray
    residuals: FloatArray
    noise_level: float
    optimal_cutoff: float


def residual_analysis(
    x: FloatArray, fs: float, cutoffs: FloatArray | None = None
) -> ResidualAnalysis:
    """Winter's residual analysis on a uniformly sampled signal without NaN."""
    if np.isnan(x).any():
        raise ValueError("residual analysis needs a gap-free signal")
    hi = min(CUTOFF_RANGE[1], max_cutoff(fs))
    fc = cutoffs if cutoffs is not None else np.linspace(CUTOFF_RANGE[0], hi, 40)
    res = np.array([np.sqrt(np.mean((x - butter_lowpass(x, fs, c)) ** 2)) for c in fc])
    # Linear fit on the upper third of the curve (noise-dominated region), extrapolated to 0 Hz.
    tail = fc >= fc[0] + (fc[-1] - fc[0]) * 2 / 3
    _slope, intercept = np.polyfit(fc[tail], res[tail], 1)
    noise = float(max(intercept, 0.0))
    above = np.flatnonzero(res <= noise)
    optimal = float(fc[above[0]]) if above.size else float(fc[-1])
    return ResidualAnalysis(cutoffs=fc, residuals=res, noise_level=noise, optimal_cutoff=optimal)


def autocorrelation_cutoff(
    x: FloatArray, fs: float, cutoffs: FloatArray | None = None, lags: int = 10
) -> float:
    """Cut-off whose residual is the most white (Challis 1999) on a gap-free uniform signal.

    The whiteness statistic is the sum of squared normalised autocorrelations of the residual at
    lags 1..``lags``: a residual that still contains movement is autocorrelated.
    """
    if np.isnan(x).any():
        raise ValueError("cut-off selection needs a gap-free signal")
    hi = min(CUTOFF_RANGE[1], max_cutoff(fs))
    fc = cutoffs if cutoffs is not None else np.linspace(CUTOFF_RANGE[0], hi, 60)

    def whiteness(c: float) -> float:
        r = x - butter_lowpass(x, fs, c)
        r = r - r.mean()
        ac = np.correlate(r, r, "full")[r.size - 1 :]
        if ac[0] <= 0:
            return 0.0
        return float(np.sum((ac[1 : lags + 1] / ac[0]) ** 2))

    return float(min(fc, key=whiteness))


class OneEuroFilter:
    """One-Euro filter (Casiez, Roussel & Vogel, CHI 2012): adaptive low-pass for real-time use.

    Kept as a benchmark baseline: it is causal (introduces lag), unlike the zero-lag Butterworth.
    """

    def __init__(self, min_cutoff: float = 1.0, beta: float = 0.01, d_cutoff: float = 1.0):
        self.min_cutoff, self.beta, self.d_cutoff = min_cutoff, beta, d_cutoff

    @staticmethod
    def _alpha(cutoff: float, dt: float) -> float:
        tau = 1.0 / (2 * np.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def __call__(self, t: FloatArray, x: FloatArray) -> FloatArray:
        out = np.full_like(x, np.nan, dtype=np.float64)
        prev_x: float | None = None
        prev_dx = 0.0
        prev_t = 0.0
        for i, (ti, xi) in enumerate(zip(t, x, strict=True)):
            if np.isnan(xi):
                prev_x = None  # restart after a gap
                continue
            if prev_x is None:
                out[i], prev_x, prev_dx, prev_t = xi, float(xi), 0.0, float(ti)
                continue
            dt = max(float(ti) - prev_t, 1e-6)
            dx = (float(xi) - prev_x) / dt
            a_d = self._alpha(self.d_cutoff, dt)
            dx_hat = a_d * dx + (1 - a_d) * prev_dx
            a = self._alpha(self.min_cutoff + self.beta * abs(dx_hat), dt)
            x_hat = a * float(xi) + (1 - a) * prev_x
            out[i], prev_x, prev_dx, prev_t = x_hat, x_hat, dx_hat, float(ti)
        return out
