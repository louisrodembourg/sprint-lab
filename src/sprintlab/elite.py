"""Elite reference clips (training slow motions) kept in a local library (ADR 0012).

Each clip is analysed like the athlete's own starts, in real time when it is a slow motion, and
gets a recorded verdict on what it may be used for:

- ``full``: fixed camera and a verified capture frame rate → angles **and** durations;
- ``posture_only``: angles only (capture rate unknown, or camera stability not verifiable);
- ``rejected``: unusable (camera moving, no start found, unreadable…), with the reasons.

Everything lives under ``data/elite/`` (gitignored): per-athlete trajectories are never published,
only aggregated statistics (Phase 3, PR C).
"""

from __future__ import annotations

import re
import unicodedata
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from sprintlab import __version__
from sprintlab.io.video import probe_video
from sprintlab.norms import StartType
from sprintlab.pose.base import PoseModel
from sprintlab.report.model import Report

ELITE_DIR = Path("data/elite")
Usage = Literal["full", "posture_only", "rejected"]

#: Reasons that make a clip unusable for any reference.
_REJECTING = frozenset(
    {"unreadable_video", "qc_fail", "camera_moved", "no_start", "implausible_events", "few_metrics"}
)


class ClipMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    clip_id: str
    athlete: str
    sex: Literal["M", "F"]
    pb_100m_s: float | None = Field(default=None, gt=0, description="100 m PB at the time")
    source_url: str = ""
    usage_note: str = "personal analysis only; not redistributed"
    start_type: StartType
    video: str = Field(description="file name of the source video (kept out of git)")
    playback_fps: float = Field(description="frame rate of the file, measured from timestamps")
    capture_fps: float | None = Field(
        default=None, description="real frame rate of the camera (slow motion), when verified"
    )
    capture_fps_check: str = Field(default="", description="how the capture rate was verified")
    time_scale: float = Field(description="real seconds per video second")
    usage: Usage
    usage_reasons: list[str] = Field(default_factory=list)
    analysed_at: str
    sprintlab_version: str = __version__


def slugify(text: str) -> str:
    """``"Noah Lyles"`` → ``"noah-lyles"``."""
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")
    if not slug:
        raise ValueError(f"cannot make an identifier from {text!r}")
    return slug


def verdict(report: Report, capture_known: bool) -> tuple[Usage, list[str]]:
    """What an analysed clip may be used for, and why."""
    codes = {r.code for r in report.reasons}
    rejecting = sorted(codes & _REJECTING)
    if rejecting or report.events is None:
        return "rejected", rejecting or ["no start events"]
    reasons = []
    if not capture_known:
        reasons.append("capture frame rate not verified: durations are not real times")
    if "camera_unverified" in codes:
        reasons.append("camera stability could not be verified")
    return ("posture_only", reasons) if reasons else ("full", [])


def ingest(
    video: Path,
    *,
    athlete: str,
    sex: Literal["M", "F"],
    start_type: StartType,
    capture_fps: float | None = None,
    capture_fps_check: str = "",
    pb_100m_s: float | None = None,
    source_url: str = "",
    root: Path = ELITE_DIR,
    model: PoseModel | None = None,
    keypoints: Path | None = None,
) -> ClipMetadata:
    """Analyse an elite clip into ``root/<athlete>/<clip>/`` and record its metadata and verdict.

    ``capture_fps`` must come with ``capture_fps_check`` (how it is known: camera settings in the
    video description, a visible clock…); without it the clip is at best ``posture_only``.
    """
    from sprintlab.analyze import analyze

    if capture_fps is not None and not capture_fps_check.strip():
        raise ValueError("say how the capture frame rate was verified (capture_fps_check)")
    playback = probe_video(video).measured_fps
    if capture_fps is not None and capture_fps < playback * 0.95:
        raise ValueError(f"capture rate {capture_fps} fps is below the file's {playback:.1f} fps")
    scale = playback / capture_fps if capture_fps else 1.0
    athlete_id = slugify(athlete)
    clip_id = f"{athlete_id}-{slugify(video.stem)}"
    out = root / athlete_id / clip_id
    report = analyze(
        video, out, model=model, keypoints=keypoints, start_type=start_type, time_scale=scale
    )
    usage, reasons = verdict(report, capture_known=capture_fps is not None)
    meta = ClipMetadata(
        clip_id=clip_id,
        athlete=athlete,
        sex=sex,
        pb_100m_s=pb_100m_s,
        source_url=source_url,
        start_type=start_type,
        video=video.name,
        playback_fps=round(playback, 3),
        capture_fps=capture_fps,
        capture_fps_check=capture_fps_check,
        time_scale=scale,
        usage=usage,
        usage_reasons=reasons,
        analysed_at=datetime.now(UTC).isoformat(timespec="seconds"),
    )
    (out / "meta.json").write_text(meta.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return meta


def library(root: Path = ELITE_DIR) -> list[ClipMetadata]:
    """Every ingested clip, by athlete then clip."""
    return [
        ClipMetadata.model_validate_json(p.read_text(encoding="utf-8"))
        for p in sorted(root.glob("*/*/meta.json"))
    ]
