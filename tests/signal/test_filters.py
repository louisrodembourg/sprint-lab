import numpy as np
import pytest

from sprintlab.signal.filters import (
    OneEuroFilter,
    autocorrelation_cutoff,
    butter_lowpass,
    fill_gaps,
    lowpass_irregular,
    max_cutoff,
    reject_spikes,
    residual_analysis,
    runs,
    uniform_grid,
)


def gait_like(t: np.ndarray, f0: float = 1.5) -> np.ndarray:
    """Fundamental + 3rd and 5th harmonics, like a joint trajectory during running."""
    w = 2 * np.pi * f0 * t
    return 100 * np.sin(w) + 30 * np.sin(3 * w + 1) + 10 * np.sin(5 * w + 2)


def rms(a: np.ndarray) -> float:
    return float(np.sqrt(np.nanmean(a**2)))


def test_runs() -> None:
    mask = np.array([0, 1, 1, 0, 1, 0, 0, 1], dtype=bool)
    assert runs(mask) == [(1, 3), (4, 5), (7, 8)]
    assert runs(np.zeros(3, dtype=bool)) == []


def test_fill_gaps_fills_short_interior_gaps_only() -> None:
    t = np.arange(30) / 60
    x = 2.0 * t
    x[3:6] = np.nan  # short interior gap: filled
    x[10:20] = np.nan  # long gap: kept
    x[:1] = np.nan  # leading: kept
    out, filled = fill_gaps(t, x, max_gap=5)
    np.testing.assert_allclose(out[3:6], 2.0 * t[3:6], atol=1e-9)
    assert np.isnan(out[10:20]).all()
    assert np.isnan(out[0])
    assert filled.sum() == 3


def test_fill_gaps_does_not_overshoot() -> None:
    # Ankle resting on the ground then rising: PCHIP must not dip below the ground level 0.
    t = np.arange(12, dtype=float)
    x = np.array([0, 0, 0, 0, np.nan, np.nan, 5, 10, 15, 20, 25, 30], dtype=float)
    out, _ = fill_gaps(t, x)
    assert np.nanmin(out) >= 0.0


def test_uniform_grid_from_variable_timestamps() -> None:
    t = np.array([0, 1, 2, 4, 5, 6]) / 60
    grid, fs = uniform_grid(t)
    assert fs == pytest.approx(60.0)
    assert grid.size == 7


def test_butterworth_removes_noise_and_keeps_signal() -> None:
    fs = 60.0
    t = np.arange(0, 4, 1 / fs)
    clean = gait_like(t)
    noisy = clean + np.random.default_rng(0).normal(0, 3, t.size)
    filtered = butter_lowpass(noisy, fs, cutoff=10.0)
    inner = slice(30, -30)  # zero-lag filters have edge transients on large moving signals
    assert rms((filtered - clean)[inner]) < 0.75 * rms((noisy - clean)[inner])
    # A pure low-frequency sine is passed almost unchanged and without lag.
    sine = np.sin(2 * np.pi * 1.0 * t)
    np.testing.assert_allclose(butter_lowpass(sine, fs, 10.0)[30:-30], sine[30:-30], atol=0.01)


def test_butterworth_filters_nan_segments_independently() -> None:
    x = np.concatenate([np.ones(40), [np.nan] * 5, 2 * np.ones(40)])
    out = butter_lowpass(x, 60.0, 8.0)
    assert np.isnan(out[40:45]).all()
    np.testing.assert_allclose(out[:40], 1.0, atol=1e-6)
    np.testing.assert_allclose(out[45:], 2.0, atol=1e-6)


def test_lowpass_irregular_handles_variable_frame_rate() -> None:
    rng = np.random.default_rng(1)
    t = np.cumsum(rng.choice([1 / 60, 1 / 30], size=240, p=[0.9, 0.1]))
    clean = gait_like(t)
    noisy = clean + rng.normal(0, 3, t.size)
    assert rms(lowpass_irregular(t, noisy, 10.0) - clean) < 0.7 * rms(noisy - clean)


def test_automatic_cutoff_is_close_to_optimal() -> None:
    # Synthetic benchmark behind ADR 0005: the autocorrelation method stays close to the oracle.
    errors_auto, errors_oracle, errors_raw = [], [], []
    for seed in range(6):
        rng = np.random.default_rng(seed)
        fs = 60.0
        t = np.arange(0, 4, 1 / fs)
        clean = gait_like(t, f0=rng.uniform(1.2, 2.0))
        noisy = clean + rng.normal(0, 3, t.size)
        fc = autocorrelation_cutoff(noisy, fs)
        assert 4.0 <= fc <= 20.0
        errors_auto.append(rms(butter_lowpass(noisy, fs, fc) - clean))
        errors_oracle.append(
            min(
                rms(butter_lowpass(noisy, fs, c) - clean)
                for c in np.linspace(2, max_cutoff(fs), 40)
            )
        )
        errors_raw.append(rms(noisy - clean))
    assert np.mean(errors_auto) < 0.85 * np.mean(errors_raw)
    assert np.mean(errors_auto) < 1.15 * np.mean(errors_oracle)


def test_residual_analysis_reports_curve() -> None:
    fs = 60.0
    x = gait_like(np.arange(0, 3, 1 / fs)) + np.random.default_rng(0).normal(0, 2, 180)
    res = residual_analysis(x, fs)
    assert res.cutoffs.size == res.residuals.size
    assert np.all(np.diff(res.residuals) <= 1e-9)  # residual decreases with the cut-off
    assert res.optimal_cutoff >= CUTOFF_MIN


CUTOFF_MIN = 2.0


@pytest.mark.parametrize("fn", [autocorrelation_cutoff, residual_analysis])
def test_cutoff_selection_rejects_nan(fn: object) -> None:
    with pytest.raises(ValueError, match="gap-free"):
        fn(np.array([1.0, np.nan, 2.0] * 20), 60.0)  # type: ignore[operator]


def test_reject_spikes_catches_jumps_not_motion() -> None:
    t = np.arange(60) / 60
    xy = np.stack([300 * t, 50 * np.sin(2 * np.pi * t)], axis=1)  # fast but smooth motion
    assert not reject_spikes(t, xy, threshold=20).any()
    xy[30:33] += [150, -80]  # hallucinated keypoint for three frames
    spikes = reject_spikes(t, xy, threshold=20)
    assert set(np.flatnonzero(spikes)) == {30, 31, 32}


def test_reject_spikes_spares_fast_samples_next_to_gaps() -> None:
    # Review finding: a one-sided window next to a gap flagged genuine fast samples.
    t = np.arange(40) / 60
    xy = np.stack([600 * t, np.zeros(40)], axis=1)  # 10 px/frame, steady
    xy[20:24] = np.nan
    assert not reject_spikes(t, xy, threshold=5).any()


def toe_step(fps: float, stance_s: float = 0.17, flight_s: float = 0.25) -> np.ndarray:
    """A toe planted, swinging 700 px forward in ``flight_s``, planted again."""
    t = np.arange(round((2 * stance_s + flight_s) * fps)) / fps
    u = np.clip((t - stance_s) / flight_s, 0.0, 1.0)
    return np.stack([t, 700 * u * u * (3 - 2 * u), 60 * np.sin(np.pi * u)], axis=1)


@pytest.mark.parametrize("fps", [30.0, 60.0])
def test_reject_spikes_keeps_a_toe_swing_and_its_landing(fps: float) -> None:
    # At 30 fps the former local linear fit removed whole landings, as fast as a spike.
    step = toe_step(fps)
    t, xy = step[:, 0], step[:, 1:]
    assert not reject_spikes(t, xy, threshold=130).any()
    landed = int(np.argmax(xy[:, 0] >= 700))
    xy[landed + 1] += [-200, -60]  # a real spike in the stance that follows
    assert np.flatnonzero(reject_spikes(t, xy, threshold=130)).tolist() == [landed + 1]


def test_reject_spikes_separates_two_close_spikes_from_the_samples_between() -> None:
    t = np.arange(20) / 60
    xy = np.zeros((20, 2))
    xy[8] = [90, 0]
    xy[10:12] = [0, -70]
    assert np.flatnonzero(reject_spikes(t, xy, threshold=20)).tolist() == [8, 10, 11]
    assert not reject_spikes(t[:2], xy[:2], threshold=20).any()  # nothing to compare with


def test_lowpass_reaches_the_last_sample_of_a_jittered_clip() -> None:
    # Phone timestamps rounded to the millisecond: the athlete's last frame was frozen on the
    # previous one, which hid a toe-off just before the athlete left the image.
    t = np.arange(300) / 30
    t[-1] -= 0.0017
    x = 600.0 * t
    out = lowpass_irregular(t, x, 6.0)
    assert out[-1] - out[-2] > 10


def test_lowpass_never_interpolates_across_gaps() -> None:
    # Review finding: values from across a gap leaked into its edges.
    t = np.arange(120) / 59.94
    x = np.concatenate([np.zeros(50), np.full(10, np.nan), np.full(60, 100.0)])
    out = lowpass_irregular(t, x, 6.0)
    assert np.isnan(out[50:60]).all()
    np.testing.assert_allclose(out[:50], 0.0, atol=1e-6)
    np.testing.assert_allclose(out[60:], 100.0, atol=1e-6)


def test_short_runs_are_dropped_and_cutoff_is_capped() -> None:
    x = np.concatenate([np.ones(5), [np.nan], np.ones(40)])
    out = butter_lowpass(x, 60.0, 8.0)
    assert np.isnan(out[:5]).all()  # too short to filter: not passed through raw
    with pytest.raises(ValueError, match="exceeds"):
        butter_lowpass(x, 30.0, 15.0)
    assert max_cutoff(30.0) < 12.0


def test_one_euro_smooths_and_restarts_after_gap() -> None:
    t = np.arange(120) / 60
    rng = np.random.default_rng(2)
    clean = np.full(120, 10.0)
    noisy = clean + rng.normal(0, 1, 120)
    noisy[60:63] = np.nan
    out = OneEuroFilter(min_cutoff=1.0, beta=0.0)(t, noisy)
    assert np.isnan(out[60:63]).all()
    assert rms(out[70:] - clean[70:]) < 0.6 * rms(noisy[70:] - clean[70:])
