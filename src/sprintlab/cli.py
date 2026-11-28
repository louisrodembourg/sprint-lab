"""Command-line interface: ``sprintlab <command>``."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from sprintlab.io.athlete import load_athlete
from sprintlab.io.video import VideoReadError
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


if __name__ == "__main__":
    app()
