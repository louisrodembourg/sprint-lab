"""Event detection from raw keypoints, with the optional start signal from the audio track."""

from __future__ import annotations

from pathlib import Path

from sprintlab.events.audio import detect_start_signal
from sprintlab.events.detect import detect_start
from sprintlab.events.model import Event, StartEvents
from sprintlab.io.keypoints import PoseSequence
from sprintlab.io.video import VideoReadError
from sprintlab.signal.clean import clean_pose

#: Light low-pass for contact detection (it differentiates positions; smoothing blurs impacts).
CONTACT_CUTOFF_HZ = 15.0
START_SIGNAL_UNCERTAINTY_S = 0.003


def detect_events(raw: PoseSequence, video: Path | None = None) -> StartEvents:
    """Detect the start events of ``raw`` keypoints; adds ``start_signal`` from ``video`` audio.

    Raises ``EventDetectionError`` (a ``ValueError``) when no block start can be found.
    """
    filtered, _ = clean_pose(raw, cutoff=CONTACT_CUTOFF_HZ)
    unfiltered, _ = clean_pose(raw, lowpass=False)  # onsets: filtering makes them appear early
    result = detect_start(filtered, unfiltered=unfiltered, video=video.name if video else None)

    first = result.get("first_movement")
    if first is None or video is None or not video.exists() or video.stat().st_size == 0:
        return result
    try:
        signal_t, warning = detect_start_signal(video, first.t)
    except VideoReadError as exc:
        signal_t, warning = None, f"audio unreadable: {exc}"
    if warning:
        result.warnings.append(warning)
    if signal_t is not None:
        frame = int(raw.frame[int(abs(raw.t - signal_t).argmin())])
        clap = Event(
            name="start_signal",
            t=round(signal_t, 5),
            frame=frame,
            uncertainty_s=START_SIGNAL_UNCERTAINTY_S,
        )
        result.events = sorted([*result.events, clap], key=lambda e: e.t)
    return result
