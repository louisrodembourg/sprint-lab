"""End-to-end analysis of one block-start video: QC → pose → events → metrics → advice → report.

Every stage that cannot support the analysis stops it with an explicit **inconclusive** report
(unreadable or failed video, no start found, too few measurable metrics) instead of advice.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import numpy as np

from sprintlab import __version__
from sprintlab.advice import load_cues, rank_advice
from sprintlab.compare import compare_all
from sprintlab.events.detect import body_height
from sprintlab.events.model import StartEvents
from sprintlab.events.pipeline import detect_events
from sprintlab.io.keypoints import PoseSequence, check_alignment
from sprintlab.io.video import VideoReadError
from sprintlab.metrics.pipeline import compute_metrics
from sprintlab.norms import StartType, load_norms
from sprintlab.pose.base import PoseModel
from sprintlab.quality.camera_motion import check_camera
from sprintlab.quality.stabilisation import CameraPath, unstabilise
from sprintlab.quality.video_qc import Status, assess_video
from sprintlab.report.curves import angle_curves
from sprintlab.report.html import Lang, write_html
from sprintlab.report.model import Reason, Report
from sprintlab.signal.clean import clean_pose

#: Below this share of measurable metrics, or this median confidence, the clip is inconclusive.
MIN_MEASURED_SHARE = 0.5
MIN_MEDIAN_CONFIDENCE = 0.4
#: A set position shorter than this is not a held "set" (the protocol asks for >= 1 s).
MIN_SET_S = 0.2

Progress = Callable[[str], None]


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")


def _finish(report: Report, out_dir: Path, lang: Lang) -> Report:
    report.files.setdefault("json", "report.json")
    report.files.setdefault("html", "report.html")
    report.save(out_dir / "report.json")
    write_html(report, out_dir / "report.html", lang)
    return report


class _ReasonTemplate:
    def __init__(self, code: str, en: str, fr: str) -> None:
        self.code, self.en, self.fr = code, en, fr

    def with_detail(self, detail: str) -> Reason:
        return Reason(code=self.code, en=self.en, fr=self.fr, detail=detail)


_UNREADABLE = _ReasonTemplate("unreadable_video", "Unreadable video", "Vidéo illisible")
_QC_FAIL = _ReasonTemplate(
    "qc_fail", "Video quality check failed", "Contrôle qualité de la vidéo échoué"
)
_QC_WARN = _ReasonTemplate("qc_warn", "Video quality warning", "Avertissement qualité vidéo")
_STALE_KEYPOINTS = _ReasonTemplate(
    "stale_keypoints",
    "Stored keypoints did not match this video: recomputed",
    "Les keypoints enregistrés ne correspondaient pas à cette vidéo : recalculés",
)
_CAMERA_MOVED = _ReasonTemplate(
    "camera_moved",
    "The camera moved (hand-held or panning): film from a fixed tripod",
    "La caméra a bougé (tenue à la main ou panoramique) : filme sur un trépied fixe",
)
_CAMERA_STABILISED = _ReasonTemplate(
    "camera_stabilised",
    "The camera moved: keypoints corrected with the background (stabilised); film from a fixed "
    "tripod for the most reliable result",
    "La caméra a bougé : keypoints corrigés grâce à l'arrière-plan (stabilisés) ; filme sur un "
    "trépied fixe pour un résultat plus fiable",
)
_CAMERA_UNVERIFIED = _ReasonTemplate(
    "camera_unverified",
    "Camera stability could not be verified (too little background texture)",
    "Stabilité de la caméra non vérifiable (arrière-plan trop uniforme)",
)
_VIDEO_REFERENCE = _ReasonTemplate(
    "video_reference",
    "No published reference for some metrics: compared with the Sprint Lab elite video library "
    "(median over at least 5 athletes, low reliability)",
    "Pas de référence publiée pour certaines mesures : comparées à la bibliothèque vidéo élite de "
    "Sprint Lab (médiane sur au moins 5 athlètes, fiabilité faible)",
)
_SLOW_MOTION = _ReasonTemplate(
    "slow_motion",
    "Slow-motion clip: times converted to real time with the declared capture frame rate",
    "Clip au ralenti : temps convertis en temps réel avec la cadence de capture déclarée",
)
_SYNTHETIC_POSE = Reason(
    code="synthetic_pose",
    en="Demo: the skeleton is a replayed synthetic start, not detected in this video",
    fr="Démo : le squelette est un départ synthétique rejoué, pas détecté dans cette vidéo",
)
_NO_START = _ReasonTemplate("no_start", "No block start found", "Aucun départ de blocs trouvé")
_IMPLAUSIBLE = _ReasonTemplate(
    "implausible_events", "No plausible block start", "Pas de départ de blocs plausible"
)
_EVENT_WARNING = _ReasonTemplate(
    "event_warning", "Event detection warning", "Avertissement de détection des événements"
)
_FEW_METRICS = _ReasonTemplate(
    "few_metrics",
    "Too few reliable metrics: no comparison or advice given",
    "Trop peu de métriques fiables : ni comparaison ni conseil",
)


_OTHER_START = Reason(
    code="block_references",
    en="Three-point start: the set-position knee angles use a three-point reference (university "
    "football players; low reliability); the other set-position angles, the reaction time and the "
    "block time have none and are not compared; the front-leg "
    "push and the first two contacts use a crouch start without blocks, the other first-step "
    "references come from block starts (marked as references from another start, half weight "
    "in the advice ranking)",
    fr="Départ trois appuis : les angles des genoux en position de départ ont une référence trois "
    "appuis (footballeurs universitaires ; fiabilité faible) ; les autres angles de la position "
    "de départ, le temps de réaction et le temps de poussée totale n'en ont pas et ne sont pas "
    "comparés ; la poussée de la jambe avant et les "
    "deux premiers appuis utilisent un départ accroupi sans blocs, les autres références des "
    "premiers appuis viennent de départs en blocs (signalées comme références d'un autre type de "
    "départ, poids divisé par deux dans le classement des conseils)",
)


def _inconclusive(report: Report, out_dir: Path, lang: Lang, reasons: list[Reason]) -> Report:
    report.verdict = "inconclusive"
    report.reasons += reasons
    return _finish(report, out_dir, lang)


_RENDER_FAILED = _ReasonTemplate(
    "render_failed",
    "The skeleton video could not be drawn",
    "La vidéo du squelette n'a pas pu être dessinée",
)


def _annotate(
    video: Path, poses: PoseSequence, events: StartEvents | None, out_dir: Path, report: Report
) -> None:
    """Draw the skeleton video, best effort: a failure is reported, never loses the report."""
    from sprintlab.render import render_overlay

    out = out_dir / "annotated.mp4"
    try:
        render_overlay(video, poses, out, events)
    except Exception as exc:  # disk, codec, OpenCV…: the measurements are still valid
        out.unlink(missing_ok=True)  # no stale overlay of an earlier run next to this report
        report.files.pop("video", None)
        report.reasons.append(_RENDER_FAILED.with_detail(f"{type(exc).__name__}: {exc}"))
        return
    report.files["video"] = "annotated.mp4"


def _annotate_anyway(video: Path, raw: PoseSequence, out_dir: Path, report: Report) -> None:
    """Skeleton video of an inconclusive clip: the measurements are not trusted, but seeing the
    detection explains why (camera moving, no start found). No phase labels: no event is trusted."""
    try:
        filtered, _ = clean_pose(raw)
    except Exception:  # too few detections to filter: draw them as detected
        filtered = raw
    _annotate(video, filtered, None, out_dir, report)


def implausible_events(events: StartEvents) -> list[str]:
    """Reasons why detected events cannot describe a block start (empty if plausible)."""
    reasons = []
    set_s = events.set_window[1] - events.set_window[0]
    if set_s < MIN_SET_S:
        reasons.append(f"set position held only {set_s:.2f} s (< {MIN_SET_S} s)")
    rear, front = events.get("rear_foot_off"), events.get("front_foot_off")
    if rear is not None and front is not None and rear.t > front.t:
        reasons.append("rear foot left the block after the front foot: front leg misdetected")
    return reasons


def _with_context(drawn: PoseSequence, raw: PoseSequence, shown: PoseSequence) -> PoseSequence:
    """``drawn``, completed by ``shown`` on the frames that are not measured (two-pass pose)."""
    context = ~raw.detected & shown.detected
    if not context.any():
        return drawn
    xy, conf, bbox = drawn.xy.copy(), drawn.conf.copy(), drawn.bbox.copy()
    xy[context], conf[context], bbox[context] = (
        shown.xy[context],
        shown.conf[context],
        shown.bbox[context],
    )
    return replace(drawn, xy=xy, conf=conf, bbox=bbox)


def analyze(
    video: Path,
    out_dir: Path,
    *,
    model: PoseModel | None = None,
    keypoints: Path | None = None,
    lang: Lang = "fr",
    pose_size: Literal["m", "x"] = "m",
    start_type: StartType = "blocks",
    render: bool = True,
    progress: Progress | None = None,
    time_scale: float = 1.0,
) -> Report:
    """Analyse ``video`` and write ``report.json``, ``report.html`` (and ``annotated.mp4``).

    ``keypoints`` reuses an existing ``.keypoints.parquet`` instead of running ``model``; a file
    that does not match the video (re-filmed or trimmed clip) is ignored and the pose recomputed.
    ``model`` defaults to RTMPose Halpe26 of ``pose_size``. ``start_type`` selects the elite
    references (a three-point start is not compared with block-start set and push values).
    ``time_scale`` converts video time to real time for slow-motion clips (playback fps / capture
    fps, e.g. 30 / 240): events, durations and curves are in real seconds; the camera check, the
    keypoints file and the annotated video stay in video time; no audio start signal is read.
    """
    if time_scale <= 0:
        raise ValueError(f"time_scale must be positive, not {time_scale}")
    step = progress or (lambda _msg: None)
    report = Report(
        generated_at=_now(),
        sprintlab_version=__version__,
        video=video.name,
        verdict="ok",
        start_type=start_type,
        time_scale=time_scale,
    )

    step("quality control")
    try:
        report.qc = assess_video(video)
    except VideoReadError as exc:
        return _inconclusive(report, out_dir, lang, [_UNREADABLE.with_detail(str(exc))])
    failed = [c for c in report.qc.checks if c.status is Status.FAIL]
    if failed:
        reasons = [_QC_FAIL.with_detail(f"{c.name}: {c.message}") for c in failed]
        return _inconclusive(report, out_dir, lang, reasons)
    report.reasons += [
        _QC_WARN.with_detail(f"{c.name}: {c.message}")
        for c in report.qc.checks
        if c.status is Status.WARN
    ]

    raw = None
    if keypoints is not None and keypoints.exists():
        step("keypoints (reused)")
        try:
            raw = PoseSequence.from_parquet(keypoints)
            check_alignment(video, raw)
            # Files from `run_pose` (athlete selected among detections: `n_people_max`) made
            # before `selection_time_scale` existed were selected in video time.
            selected_at = float(raw.meta.get("selection_time_scale", 1.0))
            selected = "n_people_max" in raw.meta
            if selected and not np.isclose(selected_at, time_scale):  # wrong limb speeds
                raise ValueError(
                    f"athlete selected at time scale {selected_at:g}, not {time_scale:g}"
                )
        except (ValueError, OSError) as exc:  # stale file (clip re-filmed / trimmed): recompute
            report.reasons.append(_STALE_KEYPOINTS.with_detail(str(exc)))
            raw = None
    if raw is None:
        step("pose estimation")
        from sprintlab.pose.runner import run_pose

        if model is None:
            from sprintlab.pose.rtmpose import RTMPoseHalpe26

            model = RTMPoseHalpe26(size=pose_size)  # created only once QC has passed
        raw = run_pose(video, model, time_scale=time_scale)
        raw.to_parquet(out_dir / "keypoints.parquet")
        report.files["keypoints"] = "keypoints.parquet"
    report.pose = {k: str(v) for k, v in raw.meta.items() if k in ("model", "pose_weights_sha256")}
    if report.pose.get("model", "").startswith("synthetic"):
        report.reasons.append(_SYNTHETIC_POSE)  # never mistaken for an analysis of the footage
    slow = time_scale != 1.0
    shown = raw  # with the joined sparse detections of a two-pass pose: for the skeleton only
    raw = raw.measured()
    # Real time for events and metrics; `raw` keeps the video time (camera check, overlay).
    timed = replace(raw, t=raw.t * time_scale) if slow else raw
    if slow:
        report.reasons.append(_SLOW_MOTION.with_detail(f"played {1 / time_scale:.3g}x slower"))

    step("camera motion")
    path: CameraPath | None = None  # set when the keypoints are stabilised
    try:
        h, _ = body_height(raw)
        camera = check_camera(video, raw, h)
    except (ValueError, VideoReadError) as exc:
        report.reasons.append(_CAMERA_UNVERIFIED.with_detail(str(exc)))
    else:
        report.camera = camera.motion
        if camera.refused:  # every event assumes a fixed camera: nothing below is valid
            reason = _CAMERA_MOVED.with_detail(camera.motion.describe())
            if render:
                step("annotated video")
                _annotate_anyway(video, shown, out_dir, report)
            return _inconclusive(report, out_dir, lang, [reason])
        if camera.steady is not None:
            path = camera.path
            report.reasons.append(_CAMERA_STABILISED.with_detail(camera.motion.describe()))
            steady = camera.steady
            timed = replace(steady, t=steady.t * time_scale) if slow else steady
        elif not camera.motion.verified:
            report.reasons.append(_CAMERA_UNVERIFIED.with_detail(camera.motion.describe()))

    step("events")
    try:
        report.events = detect_events(timed, None if slow else video)  # slow motion: no audio
    except ValueError as exc:
        if render:
            step("annotated video")
            _annotate_anyway(video, shown, out_dir, report)
        return _inconclusive(report, out_dir, lang, [_NO_START.with_detail(str(exc))])
    implausible = implausible_events(report.events)
    if implausible:
        if render:
            step("annotated video")
            _annotate_anyway(video, shown, out_dir, report)
        return _inconclusive(
            report, out_dir, lang, [_IMPLAUSIBLE.with_detail(r) for r in implausible]
        )
    report.reasons += [_EVENT_WARNING.with_detail(w) for w in report.events.warnings]

    step("metrics")
    report.metrics, report.noise_px = compute_metrics(timed, report.events)
    measured = [m for m in report.metrics if m.value is not None]
    share = len(measured) / max(len(report.metrics), 1)
    confs = sorted(m.confidence for m in measured)
    median_conf = confs[len(confs) // 2] if confs else 0.0
    if share < MIN_MEASURED_SHARE or median_conf < MIN_MEDIAN_CONFIDENCE:
        # Values are kept for inspection, but no elite comparison is shown for an unreliable clip.
        report.verdict = "inconclusive"
        report.reasons.append(
            _FEW_METRICS.with_detail(
                f"{len(measured)}/{len(report.metrics)} measurable, "
                f"median confidence {median_conf:.2f}"
            )
        )
    else:
        step("advice")
        from sprintlab.elite_profile import load_profile, references

        norms, transferred, from_video = references(start_type, load_norms(), load_profile())
        if transferred:
            report.reasons.append(_OTHER_START)
        if from_video:
            report.reasons.append(_VIDEO_REFERENCE.with_detail(", ".join(sorted(from_video))))
        report.comparisons = compare_all(report.metrics, norms)
        report.advice = rank_advice(report.comparisons, load_cues(), start_type)

    filtered, _ = clean_pose(timed)
    report.curves = angle_curves(filtered, report.events)
    if render:
        step("annotated video")
        drawn = filtered if path is None else unstabilise(filtered, path)  # image pixels
        drawn = _with_context(drawn, raw, shown)
        if slow:  # drawn on the video's own frame times; phase labels need real-time events
            _annotate(video, replace(drawn, t=raw.t), None, out_dir, report)
        else:
            _annotate(video, drawn, report.events, out_dir, report)
    step("report")
    return _finish(report, out_dir, lang)
