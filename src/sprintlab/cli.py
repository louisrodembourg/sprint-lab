"""Command-line interface: ``sprintlab <command>``."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.status import Status as Status_
from rich.table import Table

from sprintlab.geometry.calibration import CalibrationInput
from sprintlab.io.athlete import AthleteProfile, load_athlete
from sprintlab.io.video import VideoReadError
from sprintlab.norms import StartType
from sprintlab.quality.video_qc import Status, assess_video

app = typer.Typer(help="Sprint Lab: biomechanical analysis of sprint starts.", no_args_is_help=True)
console = Console()

#: Exit codes of ``sprintlab qc``: 0 ok/warn, 1 QC fail, 2 unreadable video (inconclusive).
EXIT_QC_FAIL, EXIT_UNREADABLE = 1, 2

_STYLE = {Status.OK: "green", Status.WARN: "yellow", Status.FAIL: "red"}


@app.command()
def qc(
    video: Annotated[Path, typer.Argument(exists=True, dir_okay=False, help="Video file")],
    json: Annotated[bool, typer.Option("--json", help="Print the report as JSON")] = False,
) -> None:
    """Check a video against the capture protocol before analysis.

    Exit code 0: ok or warnings, 1: quality check failed, 2: unreadable video (inconclusive).
    """
    try:
        report = assess_video(video)
    except VideoReadError as exc:
        console.print(f"[bold red]inconclusive[/]: unreadable video ({exc})")
        raise typer.Exit(code=EXIT_UNREADABLE) from exc
    if json:
        typer.echo(report.model_dump_json(indent=2))
    else:
        p = report.probe
        console.print(
            f"[bold]{video.name}[/] · {p.codec} · {p.measured_fps:.2f} fps measured"
            f" (nominal {p.nominal_fps or 0:.2f}) · {p.n_frames} frames · {p.duration_s:.2f} s"
        )
        table = Table("check", "status", "value", "message")
        for c in report.checks:
            table.add_row(c.name, f"[{_STYLE[c.status]}]{c.status}[/]", str(c.value), c.message)
        console.print(table)
        console.print(f"verdict: [bold {_STYLE[report.verdict]}]{report.verdict}[/]")
    if report.verdict is Status.FAIL:
        raise typer.Exit(code=EXIT_QC_FAIL)


@app.command()
def athlete(
    path: Annotated[Path, typer.Argument(exists=True, dir_okay=False)] = Path("data/athlete.yaml"),
) -> None:
    """Validate the athlete profile file."""
    profile = load_athlete(path)
    console.print(
        f"[green]valid[/] profile for {profile.name}: {profile.height} m, {profile.mass_kg} kg"
    )


DERIVED = Path("data/derived")


def _keypoints_path(video: Path) -> Path:
    """Where `sprintlab pose` writes the keypoints of ``video``."""
    return DERIVED / f"{video.stem}.keypoints.parquet"


def _saved_keypoints(video: Path) -> Path:
    """Keypoints already extracted for ``video`` by `sprintlab analyze` or `sprintlab pose`.

    Exits with a clear message when there are none (no traceback)."""
    for path in (DERIVED / video.stem / "keypoints.parquet", _keypoints_path(video)):
        if path.exists():
            return path
    console.print(
        f"[red]no keypoints for {video.name}[/]: run `sprintlab pose {video}` or "
        f"`sprintlab analyze {video}` first"
    )
    raise typer.Exit(1)


@app.command()
def pose(
    video: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    size: Annotated[str, typer.Option(help="RTMPose size: m (fast) or x (accurate)")] = "m",
    out: Annotated[Path | None, typer.Option(help="Output .parquet")] = None,
) -> None:
    """Estimate the athlete's 2D keypoints (Halpe26) on every frame."""
    import time

    from rich.progress import Progress

    from sprintlab.pose.rtmpose import RTMPoseHalpe26
    from sprintlab.pose.runner import run_pose

    if size not in ("m", "x"):
        raise typer.BadParameter("size must be m or x")
    model = RTMPoseHalpe26(size="m" if size == "m" else "x")
    start = time.perf_counter()
    with Progress(console=console, transient=True) as bar:
        task = bar.add_task("pose", total=None)
        poses = run_pose(video, model, progress=lambda i, n: bar.update(task, completed=i, total=n))
    elapsed = time.perf_counter() - start
    path = poses.to_parquet(out or _keypoints_path(video))
    lower = [
        poses.keypoint_names.index(k)
        for k in ("left_knee", "right_knee", "left_ankle", "right_ankle")
    ]
    detected = poses.detected
    mean_conf = float(poses.conf[detected][:, lower].mean()) if detected.any() else 0.0
    console.print(
        f"[green]saved[/] {path} · {len(poses)} frames · athlete detected on {detected.mean():.0%}"
        f" · mean knee/ankle confidence {mean_conf:.2f} · {len(poses) / elapsed:.1f} frames/s"
    )


@app.command()
def render(
    video: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    keypoints: Annotated[
        Path | None, typer.Argument(help="Defaults to the keypoints of `pose` or `analyze`")
    ] = None,
    out: Annotated[Path | None, typer.Option(help="Output video")] = None,
) -> None:
    """Draw the skeleton on the video (for visual checks)."""
    from sprintlab.events.model import StartEvents
    from sprintlab.io.keypoints import PoseSequence
    from sprintlab.render import render_overlay

    poses = PoseSequence.from_parquet(keypoints or _saved_keypoints(video))
    events_file = DERIVED / f"{video.stem}.events.json"
    events = StartEvents.load(events_file) if events_file.exists() else None
    path = render_overlay(video, poses, out or DERIVED / f"{video.stem}.overlay.mp4", events)
    console.print(f"[green]saved[/] {path}")


@app.command("annotate-export")
def annotate_export(
    videos: Annotated[list[Path], typer.Argument(exists=True, dir_okay=False)],
    out: Annotated[Path, typer.Option(help="Output dataset folder")] = Path("data/annotations/pre"),
    frames: Annotated[int, typer.Option(help="Frames per video")] = 30,
) -> None:
    """Export predicted keypoints of sampled frames as COCO pre-annotations for CVAT."""
    from sprintlab.annotation.cvat import export_preannotations
    from sprintlab.io.keypoints import PoseSequence

    clips = [(v, PoseSequence.from_parquet(_saved_keypoints(v))) for v in videos]
    path = export_preannotations(clips, out, frames_per_clip=frames)
    console.print(f"[green]saved[/] {path} (images in {out / 'images'})")


@app.command()
def clean(
    video: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    cutoff: Annotated[
        float | None, typer.Option(help="Low-pass cut-off in Hz (default: auto)")
    ] = None,
) -> None:
    """Fix left/right swaps, remove spikes, fill short gaps and low-pass filter the keypoints."""
    import numpy as np

    from sprintlab.geometry.orientation import camera_side, front_leg, running_direction
    from sprintlab.io.keypoints import PoseSequence
    from sprintlab.signal.clean import clean_pose

    raw = PoseSequence.from_parquet(_saved_keypoints(video))
    cleaned, report = clean_pose(raw, cutoff=cutoff)

    # Orientation is informative but optional: an occluded far-side ankle in the blocks or a
    # stationary athlete must not prevent saving the cleaned keypoints.
    warnings: list[str] = []
    direction: int | None = None
    lead: str | None = None
    try:
        direction = running_direction(cleaned)
    except ValueError as exc:
        warnings.append(f"running direction undetermined: {exc}")
    detected = np.flatnonzero(cleaned.detected)
    if direction is not None and detected.size:
        first = detected[cleaned.t[detected] <= cleaned.t[detected[0]] + 0.5]
        try:
            lead = str(front_leg(cleaned, first, direction))
        except ValueError as exc:
            warnings.append(f"front leg undetermined: {exc}")
    side = str(camera_side(direction)) if direction is not None else None
    cleaned.meta.update({"direction": direction, "camera_side": side, "front_leg": lead})
    path = cleaned.to_parquet(DERIVED / f"{video.stem}.clean.parquet")

    unknown = "[yellow]unknown[/]"
    direction_text = {1: "image right", -1: "image left"}.get(direction or 0, unknown)
    table = Table("item", "value")
    rows = [
        ("running direction", direction_text),
        ("side facing camera", side or unknown),
        ("front leg (first 0.5 s)", lead or unknown),
        ("left/right swaps fixed", ", ".join(f"{k} {v}" for k, v in report.side_swaps.items())),
        ("low-confidence points removed", str(report.low_conf_points)),
        ("spikes removed", str(report.spike_points)),
        ("points gap-filled", str(report.filled_points)),
        ("points in runs too short to filter", str(report.short_run_points)),
        ("cut-off", f"{report.cutoff_hz} Hz ({'auto' if report.cutoff_automatic else 'manual'})"),
    ]
    for item, value in rows:
        table.add_row(item, value)
    console.print(table)
    for warning in warnings:
        console.print(f"[yellow]warning[/]: {warning}")
    console.print(f"[green]saved[/] {path}")


@app.command()
def events(
    video: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
) -> None:
    """Detect set position, first movement, block exit and the first 4 ground contacts."""
    from sprintlab.events.pipeline import detect_events
    from sprintlab.io.keypoints import PoseSequence

    raw = PoseSequence.from_parquet(_saved_keypoints(video))
    try:
        result = detect_events(raw, video)
    except ValueError as exc:  # EventDetectionError and orientation failures
        console.print(f"[bold red]inconclusive[/]: {exc}")
        raise typer.Exit(code=EXIT_UNREADABLE) from exc
    path = result.save(DERIVED / f"{video.stem}.events.json")

    table = Table("event", "t (s)", "frame", "± ms", "side", "step")
    for e in result.events:
        table.add_row(
            e.name,
            f"{e.t:.3f}",
            str(e.frame),
            f"{e.uncertainty_s * 1000:.0f}",
            e.side or "",
            str(e.step or ""),
        )
    console.print(table)
    for c in result.contacts:
        console.print(f"step {c.step} ({c.side}): contact {c.contact_time * 1000:.0f} ms")
    for w in result.warnings:
        console.print(f"[yellow]warning[/]: {w}")
    console.print(f"[green]saved[/] {path}")


@app.command("bench-events")
def bench_events(
    trials: Annotated[int, typer.Option(help="Synthetic starts to simulate")] = 20,
    fps: Annotated[float, typer.Option(help="Simulated frame rate")] = 60.0,
    out: Annotated[Path, typer.Option(help="Result JSON")] = Path(
        "docs/benchmarks/results/events-synthetic.json"
    ),
) -> None:
    """Benchmark event detection on synthetic starts with known event times."""
    from sprintlab.events import benchmark

    results = benchmark.run(n_trials=trials, fps=fps)
    benchmark.save(results, out, fps=fps, n_trials=trials)
    console.print(benchmark.to_markdown(results, fps))
    console.print(f"[green]saved[/] {out}")


ATHLETE_FILE = Path("data/athlete.yaml")


def _scale_inputs(
    cones: Path | None, athlete: Path | None
) -> tuple[CalibrationInput | None, AthleteProfile | None]:
    """Clicked cones (JSON) and the athlete profile (``data/athlete.yaml`` when present)."""
    calibration = None
    if cones is not None:
        try:
            calibration = CalibrationInput.model_validate_json(cones.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise typer.BadParameter(f"{cones}: {exc}") from exc
    path = athlete if athlete is not None else (ATHLETE_FILE if ATHLETE_FILE.exists() else None)
    return calibration, load_athlete(path) if path is not None else None


def _start_type(value: str) -> StartType:
    if value == "blocks":
        return "blocks"
    if value in ("three-point", "three_point"):
        return "three_point"
    raise typer.BadParameter("start must be blocks or three-point")


@app.command()
def metrics(
    video: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    start: Annotated[str, typer.Option(help="Start type: blocks or three-point")] = "blocks",
) -> None:
    """Compute block-start metrics and show them next to the elite literature norms."""
    from sprintlab.compare import applicable_norms
    from sprintlab.events.model import StartEvents
    from sprintlab.io.keypoints import PoseSequence
    from sprintlab.metrics.core import REGISTRY
    from sprintlab.metrics.pipeline import compute_metrics
    from sprintlab.norms import load_norms

    start_type = _start_type(start)
    raw = PoseSequence.from_parquet(_saved_keypoints(video))
    events_file = DERIVED / f"{video.stem}.events.json"
    if not events_file.exists():
        console.print("[red]run `sprintlab events` first[/]")
        raise typer.Exit(code=1)
    values, noise, _ = compute_metrics(raw, StartEvents.load(events_file))
    norms, transferred = applicable_norms(load_norms(), start_type)
    table = Table(
        "metric", "value ± unc.", "conf", "elite mean ± sd", "vs elite", "source / reliability"
    )
    for v in values:
        spec = REGISTRY[v.metric_id]
        shown = "—" if v.value is None else f"{v.value:g} ± {v.uncertainty or 0:g} {v.unit}"
        refs = norms.get(v.metric_id, [])
        if not refs:
            table.add_row(spec.name_en, shown, f"{v.confidence:.2f}", "no norm", "", "")
        for i, n in enumerate(refs):  # every norm is shown, never only the first file's
            reading = ""
            if v.value is not None:
                score, verdict = n.assess(v.value)
                reading = (
                    f"{score:+.1f} SD {verdict}"
                    if n.better != "target"
                    else (f"{score:.1f} SD {verdict}")
                )
            flag = " [yellow](low)[/]" if n.reliability == "low" else ""
            if v.metric_id in transferred:
                flag += " [yellow](block start)[/]"
            table.add_row(
                spec.name_en if i == 0 else "",
                shown if i == 0 else "",
                f"{v.confidence:.2f}" if i == 0 else "",
                f"{n.mean:g} ± {n.sd:g}",
                reading,
                f"{n.source.citation.split('(')[0].strip()} {n.source.location}{flag}",
            )
    console.print(table)
    if transferred:
        console.print(
            "[yellow]three-point start[/]: set position and push shown without elite reference; "
            "first-step references come from block starts"
        )
    console.print(f"keypoint noise estimate: {noise:.2f} px")
    out = DERIVED / f"{video.stem}.metrics.json"
    import json

    out.write_text(json.dumps([v.model_dump() for v in values], indent=2) + "\n")
    console.print(f"[green]saved[/] {out}")


@app.command()
def analyze(
    video: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    out: Annotated[
        Path | None, typer.Option(help="Output folder (default data/derived/<video>/)")
    ] = None,
    lang: Annotated[str, typer.Option(help="Report language: fr or en")] = "fr",
    reuse: Annotated[
        bool, typer.Option(help="Reuse keypoints from a previous `analyze` or `pose` if any")
    ] = True,
    size: Annotated[str, typer.Option(help="RTMPose size: m (fast) or x (accurate)")] = "m",
    no_video: Annotated[bool, typer.Option("--no-video", help="Skip the annotated video")] = False,
    start: Annotated[
        str, typer.Option(help="Start type: blocks or three-point (no blocks, one hand down)")
    ] = "blocks",
    cones: Annotated[
        Path | None,
        typer.Option(exists=True, dir_okay=False, help="Clicked cones (JSON): distances in metres"),
    ] = None,
    athlete: Annotated[
        Path | None,
        typer.Option(
            exists=True, dir_okay=False, help="Athlete profile (default data/athlete.yaml)"
        ),
    ] = None,
) -> None:
    """Full analysis: QC, pose, events, metrics, ranked advice, HTML report and annotated video.

    Exit code 0: analysis complete, 2: inconclusive (see the report for the reasons).
    """
    from sprintlab.analyze import analyze as run_analysis
    from sprintlab.report.html import Lang

    if lang not in ("fr", "en"):
        raise typer.BadParameter("lang must be fr or en")
    if size not in ("m", "x"):
        raise typer.BadParameter("size must be m or x")
    start_type = _start_type(start)
    calibration, profile = _scale_inputs(cones, athlete)
    out_dir = out or DERIVED / video.stem
    keypoints = None
    if reuse:  # keypoints saved by a previous `analyze`, else by `sprintlab pose`
        candidates = (out_dir / "keypoints.parquet", _keypoints_path(video))
        keypoints = next((p for p in candidates if p.exists()), None)
    language: Lang = "fr" if lang == "fr" else "en"
    with console.status("analysing") as status:
        report = run_analysis(
            video,
            out_dir,
            keypoints=keypoints,
            lang=language,
            pose_size="m" if size == "m" else "x",
            start_type=start_type,
            render=not no_video,
            calibration=calibration,
            athlete=profile,
            progress=lambda msg: status.update(msg),
        )
    if report.verdict == "inconclusive":
        console.print("[bold yellow]inconclusive[/]")
    for reason in report.reasons:
        text = reason.en if language == "en" else reason.fr
        console.print(f"  - {text}" + (f": {reason.detail}" if reason.detail else ""))
    if report.advice:
        from sprintlab.report.html import metric_name

        table = Table("#", "metric", "value", "elite", "z", "conf", "priority")
        for a in report.advice:
            table.add_row(
                str(a.rank),
                metric_name(a.metric_id, language),
                f"{a.value:g} {a.unit}",
                f"{a.elite_mean:g} ± {a.elite_sd:.3g}",
                f"{a.z:+.1f}",
                f"{a.confidence:.2f}",
                f"{a.priority:.2f}",
            )
        console.print(table)
    elif report.verdict == "ok":
        console.print("no significant deviation from the elite references")
    console.print(f"[green]saved[/] {out_dir / 'report.html'}")
    if report.verdict == "inconclusive":
        raise typer.Exit(code=EXIT_UNREADABLE)


VIDEO_SUFFIXES = frozenset({".mov", ".mp4", ".m4v"})


def _natural(path: Path) -> list[object]:
    """``start_2`` before ``start_10``."""
    import re

    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", path.stem)]


def _status_updater(status: Status_, name: str) -> Callable[[str], None]:
    return lambda msg: status.update(f"{name}: {msg}")


@app.command()
def session(
    folder: Annotated[Path, typer.Argument(exists=True, file_okay=False)],
    start: Annotated[str, typer.Option(help="Start type: blocks or three-point")] = "blocks",
    lang: Annotated[str, typer.Option(help="Language of the reasons: fr or en")] = "fr",
    size: Annotated[str, typer.Option(help="RTMPose size: m (fast) or x (accurate)")] = "m",
    reuse: Annotated[
        bool, typer.Option(help="Reuse reports and keypoints of a previous analysis")
    ] = True,
    cones: Annotated[
        Path | None,
        typer.Option(exists=True, dir_okay=False, help="Clicked cones (JSON): distances in metres"),
    ] = None,
    athlete: Annotated[
        Path | None,
        typer.Option(
            exists=True, dir_okay=False, help="Athlete profile (default data/athlete.yaml)"
        ),
    ] = None,
) -> None:
    """Analyse every start of a session folder and report the athlete's own variability.

    Per metric (>= 3 conclusive starts): mean, SD (= SEM, Weir 2005), CV, the minimal difference
    to call a change real (SEM x 1.96 x sqrt 2) and a fatigue / learning trend over the starts.
    """
    import json

    from sprintlab.analyze import analyze as run_analysis
    from sprintlab.report.html import Lang, metric_name
    from sprintlab.report.model import Report
    from sprintlab.session import Start, still_significant, summarise, within_sd

    if lang not in ("fr", "en"):
        raise typer.BadParameter("lang must be fr or en")
    if size not in ("m", "x"):
        raise typer.BadParameter("size must be m or x")
    start_type = _start_type(start)
    videos = sorted(
        (p for p in folder.iterdir() if p.suffix.lower() in VIDEO_SUFFIXES), key=_natural
    )
    if not videos:
        console.print(f"[red]no video in {folder}[/] (.mov, .mp4, .m4v)")
        raise typer.Exit(1)
    stems = [v.stem for v in videos]
    if len(set(stems)) != len(stems):
        console.print(f"[red]two videos share a name in {folder}[/] (e.g. start_1.mov and .mp4)")
        raise typer.Exit(1)
    day = folder.resolve().name
    calibration, profile = _scale_inputs(cones, athlete)
    # New cones: recompute the metrics (the keypoints are still reused).
    reuse_reports = reuse and calibration is None
    seg = profile.segments if profile is not None else None
    source = "anthropometric" if seg is not None and seg.thigh and seg.shank else None
    starts = []
    for video in videos:
        # One folder per session: start_1 of two sessions never share a cached report.
        out_dir = DERIVED / "sessions" / day / video.stem
        saved = out_dir / "report.json"
        report = Report.load(saved) if reuse_reports and saved.exists() else None
        if report is not None and (report.scale.method if report.scale else None) != source:
            report = None  # the scale source changed (profile added, cones removed): recompute
        if report is not None and report.start_type != start_type:
            console.print(f"{video.name}: analysed earlier as {report.start_type}, re-analysing")
            report = None
        if report is None:
            kp = out_dir / "keypoints.parquet"
            with console.status(f"{video.name}: analysing") as status:
                report = run_analysis(
                    video,
                    out_dir,
                    keypoints=kp if reuse and kp.exists() else None,
                    lang="fr" if lang == "fr" else "en",
                    pose_size="m" if size == "m" else "x",
                    start_type=start_type,
                    render=False,
                    progress=_status_updater(status, video.name),
                    calibration=calibration,
                    athlete=profile,
                )
        console.print(f"{video.name}: {report.verdict}")
        if report.verdict != "ok":
            for r in report.reasons:
                console.print(f"  - {r.fr if lang == 'fr' else r.en}")
        starts.append(Start(video.stem, report))

    summaries = summarise(starts)
    language: Lang = "fr" if lang == "fr" else "en"
    payload = []
    for s in summaries:
        console.print(f"\n[bold]{s.start_type}[/]: {len(s.starts)} conclusive starts")
        if s.note:
            console.print(f"[yellow]{s.note}[/]")
        table = Table("metric", "n", "mean", "SD (SEM)", "CV", "min. real change", "trend")
        for m in s.metrics:
            trend = f"{m.trend_per_start:+.3g}/start" + (" [yellow]![/]" if m.trend else "")
            table.add_row(
                metric_name(m.metric_id, language),
                str(m.n),
                f"{m.mean:.3g} {m.unit}",
                f"{m.sd:.3g}",
                "-" if m.cv is None else f"{m.cv:.1%}",
                f"{m.minimal_difference:.3g} {m.unit}",
                trend,
            )
        if s.metrics:
            console.print(table)
        if s.typical_start:
            console.print(f"most typical start: {s.typical_start}")
        own = within_sd(s)
        reports = {st.label: st.report for st in starts}
        significant = {label: still_significant(reports[label], own) for label in s.starts}
        payload.append({**s.model_dump(), "significant_with_own_variability": significant})
    out = DERIVED / f"session-{day}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    console.print(f"[green]saved[/] {out}")


@app.command("ingest-elite")
def ingest_elite(
    video: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    athlete: Annotated[str, typer.Option(help="Athlete name, e.g. 'Noah Lyles'")],
    sex: Annotated[str, typer.Option(help="M or F")],
    start: Annotated[str, typer.Option(help="Start type: blocks or three-point")] = "blocks",
    capture_fps: Annotated[
        float | None, typer.Option(help="Real camera frame rate of a slow motion (e.g. 240)")
    ] = None,
    capture_check: Annotated[
        str, typer.Option(help="How the capture rate is known (required with --capture-fps)")
    ] = "",
    pb: Annotated[float | None, typer.Option(help="100 m personal best at the time (s)")] = None,
    source: Annotated[str, typer.Option(help="Where the clip comes from (URL)")] = "",
    overwrite: Annotated[
        bool, typer.Option(help="Replace a clip already in the library (keypoints reused)")
    ] = False,
) -> None:
    """Add an elite clip to the local library (data/elite/, never committed) with its verdict."""
    from sprintlab.elite import ingest

    if sex not in ("M", "F"):
        raise typer.BadParameter("sex must be M or F")
    with console.status("analysing the elite clip"):
        try:
            meta = ingest(
                video,
                athlete=athlete,
                sex="M" if sex == "M" else "F",
                start_type=_start_type(start),
                capture_fps=capture_fps,
                capture_fps_check=capture_check,
                pb_100m_s=pb,
                source_url=source,
                overwrite=overwrite,
            )
        except ValueError as exc:
            raise typer.BadParameter(str(exc)) from exc
    colour = {"full": "green", "posture_only": "yellow", "rejected": "red"}[meta.usage]
    console.print(f"[bold {colour}]{meta.usage}[/] {meta.clip_id} (time scale {meta.time_scale:g})")
    for reason in meta.usage_reasons:
        console.print(f"  - {reason.fr}" + (f": {reason.detail}" if reason.detail else ""))


@app.command("elite-list")
def elite_list() -> None:
    """The local elite library: clips, athletes and what each clip may be used for."""
    from sprintlab.elite import library, slugify

    clips = library()
    table = Table("clip", "athlete", "start", "capture fps", "usage")
    for m in clips:
        cap = f"{m.capture_fps:g}" if m.capture_fps else "?"
        table.add_row(m.clip_id, m.athlete, m.start_type, cap, m.usage)
    console.print(table)
    athletes = {slugify(m.athlete) for m in clips if m.usage != "rejected"}
    console.print(f"{len(clips)} clips, {len(athletes)} usable athletes")


@app.command("elite-profile")
def elite_profile(
    min_athletes: Annotated[int, typer.Option(help="Athletes needed per metric")] = 5,
) -> None:
    """Aggregate the local elite library into artifacts/elite_profile.json (aggregates only)."""
    from sprintlab.elite import slugify
    from sprintlab.elite_profile import TABLE_PATH, build_profile, library_reports, write_profile

    if min_athletes < 5:
        raise typer.BadParameter("at least 5 athletes per metric (ADR 0013)")

    clips = library_reports()
    profile = build_profile(clips, min_athletes=min_athletes)
    athletes = {slugify(m.athlete) for m, _ in clips if m.usage != "rejected"}
    console.print(f"{len(clips)} clips, {len(athletes)} usable athletes")
    if not profile.entries:
        console.print(
            f"[yellow]no metric has {profile.min_athletes} usable athletes: nothing written"
        )
        return
    write_profile(profile)
    console.print(
        f"[green]{len(profile.entries)} metrics[/] → artifacts/elite_profile.json and "
        f"{TABLE_PATH.name}"
    )


@app.command("docs-metrics")
def docs_metrics() -> None:
    """Regenerate docs/metrics from the metric registry and the norms."""
    from sprintlab.metrics.docs import write_all

    paths = write_all()
    console.print(f"[green]wrote[/] {len(paths)} files in {paths[0].parent}")


@app.command()
def serve(
    host: Annotated[str, typer.Option(help="Interface (local only by default)")] = "127.0.0.1",
    port: Annotated[int, typer.Option(help="Port")] = 8000,
) -> None:
    """Run the web API (videos and results in data/app/, see SPRINTLAB_APP_DATA)."""
    try:
        import uvicorn

        from sprintlab_api.app import create_app
    except ImportError as exc:
        console.print(f"[red]the web API needs the api extra[/] (uv sync --extra api): {exc}")
        raise typer.Exit(code=1) from exc
    uvicorn.run(create_app(), host=host, port=port)


@app.command()
def openapi(
    out: Annotated[Path, typer.Option(help="Output file")] = Path("docs/api/openapi.json"),
) -> None:
    """Regenerate docs/api/openapi.json (source of the web client types); run from the repo."""
    from sprintlab_api.openapi import write_openapi

    console.print(f"[green]wrote[/] {write_openapi(out)}")


if __name__ == "__main__":
    app()
