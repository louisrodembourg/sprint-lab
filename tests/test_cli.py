import json
from pathlib import Path

from typer.testing import CliRunner

from sprintlab.cli import app
from tests.synthetic_video import checkerboard, constant, write_video

runner = CliRunner()
EXAMPLE = Path(__file__).parents[1] / "examples" / "athlete.example.yaml"


def test_qc_table_output_and_exit_code(tmp_path: Path) -> None:
    good = write_video(
        tmp_path / "good.mp4", constant(60, 150), frame=checkerboard(720, 1280, 16), audio=True
    )
    result = runner.invoke(app, ["qc", str(good)])
    assert result.exit_code == 0, result.output
    assert "verdict" in result.output

    bad = write_video(tmp_path / "bad.mp4", constant(15, 20))
    assert runner.invoke(app, ["qc", str(bad)]).exit_code == 1


def test_qc_json_output(tmp_path: Path) -> None:
    video = write_video(tmp_path / "v.mp4", constant(60, 150))
    result = runner.invoke(app, ["qc", "--json", str(video)])
    report = json.loads(result.output)
    assert report["verdict"] in {"ok", "warn", "fail"}
    assert report["probe"]["n_frames"] == 150
    assert {c["name"] for c in report["checks"]} >= {"fps", "sharpness", "duration"}


def test_athlete_command_validates_profile() -> None:
    result = runner.invoke(app, ["athlete", str(EXAMPLE)])
    assert result.exit_code == 0, result.output
    assert "valid" in result.output


def test_qc_unreadable_video_is_inconclusive(tmp_path: Path) -> None:
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(b"not a video")
    single = write_video(tmp_path / "one.mp4", [])
    for path in (broken, single):
        result = runner.invoke(app, ["qc", str(path)])
        assert result.exit_code == 2, result.output
        assert "inconclusive" in result.output
