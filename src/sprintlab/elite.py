"""Elite reference clips (training slow motions) kept in a local library (ADR 0012).

Each clip is analysed like the athlete's own starts, in real time when it is a slow motion, and
gets a recorded verdict on what it may be used for:

- ``full``: fixed camera and a verified capture frame rate → angles **and** durations;
- ``posture_only``: angles only (capture rate unknown, camera stability not verifiable, or a camera
  motion corrected by stabilisation: parallax may bias times and distances);
- ``rejected``: unusable (camera moving, no start found, unreadable…), with the reasons.

Everything lives under ``data/elite/`` (gitignored): per-athlete trajectories are never published,
only aggregated statistics (Phase 3, PR C).
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import unicodedata
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from sprintlab import __version__
from sprintlab.io.video import VideoReadError, probe_video
from sprintlab.norms import StartType
from sprintlab.pose.base import PoseModel
from sprintlab.report.model import Reason, Report

#: One library for the CLI and the app (``SPRINTLAB_ELITE_DIR``, ``/data/elite`` in Docker).
ELITE_DIR = Path(os.environ.get("SPRINTLAB_ELITE_DIR", "data/elite"))
PROXY = "proxy.mp4"
log = logging.getLogger(__name__)
Usage = Literal["full", "posture_only", "rejected"]

#: Reasons that make a clip unusable for any reference.
_REJECTING = frozenset(
    {
        "unreadable_video",
        "qc_fail",
        "camera_moved",
        "no_start",
        "implausible_events",
        "few_metrics",
        "synthetic_pose",  # a replayed skeleton is not a measurement of the footage
    }
)
#: A capture rate within this fraction of the file's rate is real time (59.94 vs 60 fps).
REAL_TIME_TOLERANCE = 0.05

_NO_CAPTURE_RATE = Reason(
    code="capture_rate_unknown",
    en="Capture frame rate not verified: durations are not real times (angles only)",
    fr="Cadence de capture non vérifiée : les durées ne sont pas en temps réel (angles seulement)",
)
_CAMERA_STABILISED = Reason(
    code="camera_stabilised",
    en="Camera motion corrected: parallax may bias times and distances (angles only, ADR 0017)",
    fr="Mouvement de caméra corrigé : la parallaxe peut fausser durées et distances "
    "(angles seulement, ADR 0017)",
)
_CAMERA_UNVERIFIED = Reason(
    code="camera_unverified",
    en="Camera stability could not be verified (angles only)",
    fr="Stabilité de la caméra non vérifiable (angles seulement)",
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
    usage_reasons: list[Reason] = Field(default_factory=list)
    analysed_at: str
    sprintlab_version: str = __version__


def slugify(text: str) -> str:
    """``"Noah Lyles"`` → ``"noah-lyles"``."""
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")
    if not slug:
        raise ValueError(f"cannot make an identifier from {text!r}")
    return slug


def verdict(report: Report, capture_known: bool) -> tuple[Usage, list[Reason]]:
    """What an analysed clip may be used for, and why (bilingual reasons)."""
    rejecting = [r for r in report.reasons if r.code in _REJECTING]
    if rejecting:
        return "rejected", rejecting
    if report.events is None:
        return "rejected", [Reason(code="no_events", en="No start events", fr="Aucun événement")]
    reasons = [] if capture_known else [_NO_CAPTURE_RATE]
    if any(r.code == "camera_unverified" for r in report.reasons):
        reasons.append(_CAMERA_UNVERIFIED)
    if any(r.code == "camera_stabilised" for r in report.reasons):
        reasons.append(_CAMERA_STABILISED)  # TV / training footage often pans or dollies
    return ("posture_only", reasons) if reasons else ("full", [])


def time_scale_of(playback_fps: float, capture_fps: float | None) -> float:
    """Real seconds per video second; exactly 1 for a real-time clip (59.94 vs 60 fps)."""
    if capture_fps is None or abs(capture_fps / playback_fps - 1) <= REAL_TIME_TOLERANCE:
        return 1.0
    return playback_fps / capture_fps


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
    overwrite: bool = False,
) -> ClipMetadata:
    """Analyse an elite clip into ``root/<athlete>/<clip>/`` and record its metadata and verdict.

    ``capture_fps`` must come with ``capture_fps_check`` (how it is known: camera settings in the
    video description, a visible clock…); without it the clip is at best ``posture_only``. A clip
    already in the library is refused unless ``overwrite``; its keypoints are then reused.
    """
    from sprintlab.analyze import analyze

    if capture_fps is not None and not capture_fps_check.strip():
        raise ValueError("say how the capture frame rate was verified (capture_fps_check)")
    try:
        playback = probe_video(video).measured_fps
    except VideoReadError as exc:
        raise ValueError(f"unreadable video {video.name}: {exc}") from exc
    if capture_fps is not None and capture_fps < playback * (1 - REAL_TIME_TOLERANCE):
        raise ValueError(f"capture rate {capture_fps} fps is below the file's {playback:.1f} fps")
    scale = time_scale_of(playback, capture_fps)
    athlete_id = slugify(athlete)
    clip_id = f"{athlete_id}-{slugify(video.stem)}"
    out = root / athlete_id / clip_id
    stored = out / "keypoints.parquet"
    if (out / "meta.json").exists() and not overwrite:
        raise ValueError(f"{clip_id} is already in the library: rename the file or overwrite")
    if keypoints is not None and keypoints.resolve() != stored.resolve():
        out.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(keypoints, stored)  # the library keeps the keypoints it was built from
    if stored.exists():
        keypoints = stored  # re-ingesting (new capture rate…) does not re-run pose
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
    if usage != "rejected" and not (out / PROXY).exists():  # re-ingesting keeps the copy
        _browser_copy(video, out / PROXY)
    (out / "meta.json").write_text(meta.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return meta


def _browser_copy(video: Path, out: Path) -> None:
    """H.264 copy for the web comparison (video frame times kept); best effort. ``make_proxy``
    writes a ``.part`` file and renames it, so a server streaming the old copy never reads half."""
    from sprintlab.render import make_proxy

    try:
        make_proxy(video, out)
    except Exception:  # the library entry is still valid without it
        log.exception("no browser copy of %s", video.name)


def library(root: Path = ELITE_DIR) -> list[ClipMetadata]:
    """Every ingested clip, by athlete then clip."""
    return [
        ClipMetadata.model_validate_json(p.read_text(encoding="utf-8"))
        for p in sorted(root.glob("*/*/meta.json"))
    ]
