"""Start signal (clap or gun) from the video's audio track.

The protocol asks for a sharp clap at the "gun" moment. Its onset is the first sample whose short
energy envelope rises far above the background, searched in the second before the first movement
(reaction times of trained sprinters are ~0.1-0.2 s; the IAAF false-start limit is 0.100 s).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from sprintlab.io.video import read_audio

ENVELOPE_S = 0.002
SEARCH_BEFORE_S = (1.0, 0.05)  # window [first_movement - 1.0 s, first_movement - 0.05 s]
SNR_FACTOR = 8.0  # onset: envelope > median + SNR_FACTOR x MAD of the background
PLAUSIBLE_REACTION_S = (0.08, 0.5)


def detect_start_signal(video: Path, first_movement_t: float) -> tuple[float | None, str | None]:
    """Return ``(t, warning)``: the start-signal time in clip time, or None with a reason."""
    audio = read_audio(video)
    if audio is None:
        return None, "no audio track: start signal unavailable"
    t, x, rate = audio
    win = max(1, round(ENVELOPE_S * rate))
    env = np.sqrt(np.convolve(x**2, np.ones(win) / win, mode="same"))
    lo, hi = first_movement_t - SEARCH_BEFORE_S[0], first_movement_t - SEARCH_BEFORE_S[1]
    sel = (t >= lo) & (t <= hi)
    if sel.sum() < 10 * win:
        return None, "audio does not cover the second before the first movement"
    background = env[sel]
    med = float(np.median(background))
    mad = float(np.median(np.abs(background - med))) + 1e-12
    above = np.flatnonzero(sel & (env > med + SNR_FACTOR * mad) & (env > 4 * med + 1e-9))
    if above.size == 0:
        return None, "no clear clap found before the first movement"
    onset = float(t[above[0]])
    reaction = first_movement_t - onset
    if not PLAUSIBLE_REACTION_S[0] <= reaction <= PLAUSIBLE_REACTION_S[1]:
        return onset, f"implausible reaction time {reaction * 1000:.0f} ms: check the clap"
    return onset, None
