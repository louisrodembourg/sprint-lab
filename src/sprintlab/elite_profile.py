"""Aggregated elite profile from the local video library (ADR 0013).

Per metric and start type: the median over athletes (each athlete counted once, as the median of
their clips, athletes identified by their slug) and a robust SD (1.4826 x MAD, never below the
typical measurement uncertainty). Only aggregates are written to the repository
(``artifacts/elite_profile.json``), only for metrics measured on at least ``MIN_ATHLETES`` athletes,
and without names. With an odd number of athletes the median is one (unnamed) athlete's own value.
Values below the advice confidence threshold are left out.

The profile is a reference of last resort: a metric uses it only when the literature has no
reference for the clip's start type (not even a flagged proxy), with ``reliability: low``.
"""

from __future__ import annotations

import logging
import statistics
import subprocess
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

import sprintlab.metrics  # noqa: F401  (registers every metric)
from sprintlab import __version__
from sprintlab.advice import MIN_CONFIDENCE
from sprintlab.compare import applicable_norms
from sprintlab.elite import ELITE_DIR, ClipMetadata, library, slugify
from sprintlab.metrics.core import REGISTRY, Unit
from sprintlab.norms import Norm, Population, Source, StartType, load_norms
from sprintlab.report.model import Report

ROOT = Path(__file__).resolve().parents[2]
PROFILE_PATH = ROOT / "artifacts" / "elite_profile.json"
TABLE_PATH = ROOT / "docs" / "benchmarks" / "elite-video-profile.md"
MIN_ATHLETES = 5
MAD_TO_SD = 1.4826
COHORT = "video_library"
log = logging.getLogger(__name__)


class ProfileEntry(BaseModel):
    model_config = ConfigDict(frozen=True)

    metric_id: str
    start_type: StartType
    unit: Unit
    median: float
    sd: float = Field(gt=0, description="robust SD: 1.4826 x median absolute deviation")
    n_athletes: int
    n_clips: int


class EliteProfile(BaseModel):
    generated_at: str
    sprintlab_version: str = __version__
    git_commit: str = ""
    pose_models: list[str] = Field(default_factory=list)
    min_athletes: int = MIN_ATHLETES
    entries: list[ProfileEntry] = Field(default_factory=list)


def _git_commit() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return ""
    return out.stdout.strip()


def build_profile(
    clips: Sequence[tuple[ClipMetadata, Report]], min_athletes: int = MIN_ATHLETES
) -> EliteProfile:
    """Aggregate usable clips; durations only from clips whose times are real (``full``)."""
    # metric, start type -> athlete -> values of their clips
    values: dict[tuple[str, StartType], dict[str, list[float]]] = {}
    uncertainties: dict[tuple[str, StartType], list[float]] = {}
    units: dict[str, Unit] = {}
    models: set[str] = set()
    for meta, report in clips:
        if meta.usage == "rejected":
            continue
        models.add(str(report.pose.get("model", "?")))
        athlete = slugify(meta.athlete)  # "Noah Lyles" and "noah  lyles" are one athlete
        for m in report.metrics:
            if m.value is None or m.confidence < MIN_CONFIDENCE:
                continue
            if m.unit == "s" and meta.usage != "full":  # times are real only in full clips
                continue
            key = (m.metric_id, meta.start_type)
            values.setdefault(key, {}).setdefault(athlete, []).append(m.value)
            if m.uncertainty:
                uncertainties.setdefault(key, []).append(m.uncertainty)
            units[m.metric_id] = m.unit
    entries = []
    for (metric_id, start_type), by_athlete in sorted(values.items()):
        if len(by_athlete) < min_athletes:
            continue
        per_athlete = [statistics.median(v) for v in by_athlete.values()]
        centre = statistics.median(per_athlete)
        mad = statistics.median(abs(v - centre) for v in per_athlete)
        # Frame-quantised times often tie: the spread is never below the measurement uncertainty.
        floor = statistics.median(uncertainties.get((metric_id, start_type), [0.0]))
        sd = max(MAD_TO_SD * mad, floor)
        if sd <= 0:  # identical values and no uncertainty: nothing to compare against
            log.info("%s (%s): no spread, left out", metric_id, start_type)
            continue
        entries.append(
            ProfileEntry(
                metric_id=metric_id,
                start_type=start_type,
                unit=units[metric_id],
                median=round(centre, 4),
                sd=round(sd, 4),
                n_athletes=len(by_athlete),
                n_clips=sum(len(v) for v in by_athlete.values()),
            )
        )
    return EliteProfile(
        generated_at=datetime.now(UTC).isoformat(timespec="seconds"),
        git_commit=_git_commit(),
        pose_models=sorted(models),
        min_athletes=min_athletes,
        entries=entries,
    )


def library_reports(root: Path = ELITE_DIR) -> list[tuple[ClipMetadata, Report]]:
    """The analysed clips of the local library with their reports."""
    out = []
    for meta in library(root):
        path = root / slugify(meta.athlete) / meta.clip_id / "report.json"
        if path.exists():
            out.append((meta, Report.load(path)))
    return out


def markdown_table(profile: EliteProfile) -> str:
    lines = [
        "# Elite video profile",
        "",
        f"Aggregated from the local library of training slow motions (ADR 0013): median over "
        f"athletes, robust SD (1.4826 x MAD), only metrics measured on at least "
        f"{profile.min_athletes} athletes. Generated {profile.generated_at} "
        f"(commit {profile.git_commit or '?'}, sprintlab {profile.sprintlab_version}, pose "
        f"{', '.join(profile.pose_models) or '?'}).",
        "",
    ]
    if not profile.entries:
        lines.append(f"No metric has {profile.min_athletes} usable athletes yet.")
        return "\n".join(lines) + "\n"
    lines += [
        "| metric | start | median | robust SD | athletes | clips |",
        "|---|---|---|---|---|---|",
    ]
    for e in profile.entries:
        lines.append(
            f"| {e.metric_id} | {e.start_type} | {e.median:g} {e.unit} | {e.sd:g} | "
            f"{e.n_athletes} | {e.n_clips} |"
        )
    return "\n".join(lines) + "\n"


def write_profile(
    profile: EliteProfile, path: Path = PROFILE_PATH, table: Path = TABLE_PATH
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(profile.model_dump_json(indent=2) + "\n", encoding="utf-8")
    table.parent.mkdir(parents=True, exist_ok=True)
    table.write_text(markdown_table(profile), encoding="utf-8")


def load_profile(path: Path = PROFILE_PATH) -> EliteProfile | None:
    """The committed profile, or None (absent, unreadable or from another schema: never fatal)."""
    if not path.exists():
        return None
    try:
        return EliteProfile.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValidationError, ValueError) as exc:
        log.warning("elite video profile ignored (%s): %s", path, exc)
        return None


def video_norm(entry: ProfileEntry, profile: EliteProfile) -> Norm:
    """A profile entry as a norm: its own cohort (never pooled with the literature), low weight."""
    return Norm(
        norm_id=f"{entry.metric_id}__{COHORT}_{entry.start_type}",
        metric_id=entry.metric_id,
        mean=entry.median,
        sd=entry.sd,
        unit=entry.unit,
        population=Population(
            level="Elite training slow motions (Sprint Lab video library)",
            sex="mixed",
            n=entry.n_athletes,
            cohort=COHORT,
        ),
        start_type=entry.start_type,
        method="2D side-view video, RTMPose Halpe26, Sprint Lab pipeline (median over athletes)",
        source=Source(
            citation="Sprint Lab elite video library",
            doi="n/a",
            location=f"artifacts/elite_profile.json ({profile.generated_at})",
            accessed_via="computed from the local library",
        ),
        definition_match="Same pipeline and definition as the athlete's own measurement.",
        better="target",
        evidence_level="C",
        importance=0.2,
        importance_rationale=(
            "Descriptive video reference, used only where the literature has none. "
            "Judgement-based weight, kept low."
        ),
        reliability="low",
    )


def references(
    start_type: StartType,
    literature: Mapping[str, Sequence[Norm]] | None = None,
    profile: EliteProfile | None = None,
) -> tuple[dict[str, list[Norm]], set[str], set[str]]:
    """Norms for a clip: the literature first (``applicable_norms``), then the video profile for
    metrics the literature does not cover. Returns (norms, transferred, from_video)."""
    lit = load_norms() if literature is None else literature
    norms, transferred = applicable_norms(lit, start_type)
    from_video: set[str] = set()
    if profile is None:
        return norms, transferred, from_video
    for entry in profile.entries:
        usable = entry.start_type == start_type and entry.metric_id in REGISTRY
        if usable and entry.metric_id not in norms:
            norms[entry.metric_id] = [video_norm(entry, profile)]
            from_video.add(entry.metric_id)
    return norms, transferred, from_video
