import json
from pathlib import Path

import pytest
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


def test_render_and_annotate_export_commands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.fakes import pose_sequence

    monkeypatch.chdir(tmp_path)
    video = write_video(tmp_path / "clip.mp4", constant(60, 10))
    pose_sequence(n=10).to_parquet(tmp_path / "data/derived/clip.keypoints.parquet")

    result = runner.invoke(app, ["render", str(video)])
    assert result.exit_code == 0, result.output
    assert (tmp_path / "data/derived/clip.overlay.mp4").exists()

    result = runner.invoke(app, ["annotate-export", str(video), "--frames", "3"])
    assert result.exit_code == 0, result.output
    assert len(list((tmp_path / "data/annotations/pre/images").glob("*.jpg"))) == 3


def test_clean_command(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.geometry.test_geometry import running_athlete

    monkeypatch.chdir(tmp_path)
    video = tmp_path / "start.mp4"
    video.write_bytes(b"")  # only the keypoints file is read
    running_athlete(direction=-1).to_parquet(tmp_path / "data/derived/start.keypoints.parquet")
    result = runner.invoke(app, ["clean", str(video)])
    assert result.exit_code == 0, result.output
    assert "image left" in result.output
    assert (tmp_path / "data/derived/start.clean.parquet").exists()


def test_clean_command_survives_missing_ankle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from dataclasses import replace

    from sprintlab.pose.skeleton import INDEX
    from tests.geometry.test_geometry import running_athlete

    monkeypatch.chdir(tmp_path)
    seq = running_athlete(direction=1)
    conf = seq.conf.copy()
    conf[:40, INDEX["left_ankle"]] = 0.05  # far-side ankle occluded in the blocks
    replace(seq, conf=conf).to_parquet(tmp_path / "data/derived/s.keypoints.parquet")
    video = tmp_path / "s.mp4"
    video.write_bytes(b"")
    result = runner.invoke(app, ["clean", str(video)])
    assert result.exit_code == 0, result.output
    assert "front leg undetermined" in result.output
    assert (tmp_path / "data/derived/s.clean.parquet").exists()


def test_events_command(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import json

    from sprintlab.events.synthetic import synthetic_start

    monkeypatch.chdir(tmp_path)
    synthetic_start().to_parquet(tmp_path / "data/derived/start.keypoints.parquet")
    video = tmp_path / "start.mp4"
    video.write_bytes(b"")  # empty: keypoints only, audio skipped
    result = runner.invoke(app, ["events", str(video)])
    assert result.exit_code == 0, result.output
    saved = json.loads((tmp_path / "data/derived/start.events.json").read_text())
    assert len(saved["contacts"]) == 4
    assert "step 1" in result.output


def test_events_command_is_inconclusive_without_visible_ankle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sprintlab.events.synthetic import synthetic_start
    from sprintlab.pose.skeleton import INDEX

    monkeypatch.chdir(tmp_path)
    seq = synthetic_start()
    for part in ("ankle", "big_toe", "small_toe", "heel"):
        seq.conf[:, INDEX[f"left_{part}"]] = 0.05  # far foot never visible
    seq.to_parquet(tmp_path / "data/derived/start.keypoints.parquet")
    video = tmp_path / "start.mp4"
    video.write_bytes(b"")
    result = runner.invoke(app, ["events", str(video)])
    assert result.exit_code == 2, result.output
    assert "inconclusive" in result.output


def test_analyze_command(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from sprintlab.events.synthetic import synthetic_start

    monkeypatch.chdir(tmp_path)
    seq = synthetic_start(realistic=True)
    video = write_video(
        tmp_path / "start.mp4", constant(60, len(seq)), frame=checkerboard(720, 1280, 16)
    )
    seq.to_parquet(tmp_path / "data/derived/start.keypoints.parquet")
    result = runner.invoke(app, ["analyze", str(video), "--no-video", "--lang", "en"])
    assert result.exit_code == 0, result.output
    assert "priority" in result.output
    assert (tmp_path / "data/derived/start/report.html").exists()

    assert runner.invoke(app, ["analyze", str(video), "--lang", "de"]).exit_code != 0
    assert runner.invoke(app, ["analyze", str(video), "--start", "crouch"]).exit_code != 0
    result = runner.invoke(
        app, ["analyze", str(video), "--no-video", "--start", "three-point", "--out", "tp"]
    )
    assert result.exit_code == 0, result.output
    assert "Départ trois appuis" in result.output

    bad = write_video(tmp_path / "bad.mp4", constant(15, 20))
    result = runner.invoke(app, ["analyze", str(bad), "--no-reuse"], catch_exceptions=False)
    assert result.exit_code == 2, result.output
    assert "inconclusive" in result.output


def test_events_then_metrics_commands(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from sprintlab.events.synthetic import synthetic_start

    monkeypatch.chdir(tmp_path)
    seq = synthetic_start()
    video = write_video(tmp_path / "s.mp4", constant(60, len(seq)))
    seq.to_parquet(tmp_path / "data/derived/s.keypoints.parquet")
    assert runner.invoke(app, ["metrics", str(video)]).exit_code == 1  # events first
    result = runner.invoke(app, ["events", str(video)])
    assert result.exit_code == 0, result.output
    result = runner.invoke(app, ["metrics", str(video), "--start", "three-point"])
    assert result.exit_code == 0, result.output
    assert "three-point start" in result.output
    assert (tmp_path / "data/derived/s.metrics.json").exists()


def test_commands_find_the_keypoints_of_analyze(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sprintlab.events.synthetic import synthetic_start

    monkeypatch.chdir(tmp_path)
    seq = synthetic_start()
    video = write_video(tmp_path / "a.mp4", constant(60, len(seq)))
    result = runner.invoke(app, ["events", str(video)], catch_exceptions=False)
    assert result.exit_code == 1
    assert "no keypoints for a.mp4" in result.output  # a clear message, not a traceback

    seq.to_parquet(tmp_path / "data/derived/a/keypoints.parquet")  # written by `analyze`
    result = runner.invoke(app, ["events", str(video)])
    assert result.exit_code == 0, result.output


def test_session_command(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import json

    from sprintlab.events.synthetic import synthetic_start

    monkeypatch.chdir(tmp_path)
    folder = tmp_path / "2026-12-02"
    folder.mkdir()
    for i, seed in enumerate((1, 2, 3, 4), start=1):
        seq = synthetic_start(realistic=True, seed=seed)
        write_video(
            folder / f"start_{i}.mp4", constant(60, len(seq)), frame=checkerboard(720, 1280, 16)
        )
        seq.to_parquet(tmp_path / f"data/derived/sessions/2026-12-02/start_{i}/keypoints.parquet")
    (folder / "notes.txt").write_text("not a video")
    result = runner.invoke(app, ["session", str(folder), "--start", "three-point"])
    assert result.exit_code == 0, result.output
    assert "4 conclusive starts" in result.output
    payload = json.loads((tmp_path / "data/derived/session-2026-12-02.json").read_text())
    assert (tmp_path / "data/derived/sessions/2026-12-02/start_1/report.json").exists()
    (summary,) = payload
    assert summary["start_type"] == "three_point"
    assert summary["starts"] == ["start_1", "start_2", "start_3", "start_4"]
    assert summary["metrics"]
    assert set(summary["significant_with_own_variability"]) == set(summary["starts"])

    # the second run reuses the reports, unless they were analysed as another start type
    assert runner.invoke(app, ["session", str(folder), "--start", "three-point"]).exit_code == 0
    result = runner.invoke(app, ["session", str(folder), "--start", "blocks"])
    assert result.exit_code == 0, result.output
    assert "re-analysing" in result.output
    (blocks,) = json.loads((tmp_path / "data/derived/session-2026-12-02.json").read_text())
    assert blocks["start_type"] == "blocks"

    # a profile added later: the cached reports have no scale, so they are recomputed
    from sprintlab.events.synthetic import PX_PER_M, SHANK, THIGH

    (tmp_path / "data/athlete.yaml").write_text(
        f"name: test\nsex: M\nheight: 1.8\nmass_kg: 75\n"
        f"segments: {{thigh: {THIGH / PX_PER_M:.3f}, shank: {SHANK / PX_PER_M:.3f}}}\n"
    )
    result = runner.invoke(app, ["session", str(folder), "--start", "blocks"])
    assert result.exit_code == 0, result.output
    report = json.loads(
        (tmp_path / "data/derived/sessions/2026-12-02/start_1/report.json").read_text()
    )
    assert report["scale"]["method"] == "anthropometric"
    (folder / "start_1.mov").write_bytes((folder / "start_1.mp4").read_bytes())
    result = runner.invoke(app, ["session", str(folder)])
    assert result.exit_code == 1
    assert "share a name" in result.output

    empty = tmp_path / "empty"
    empty.mkdir()
    result = runner.invoke(app, ["session", str(empty)])
    assert result.exit_code == 1
    assert "no video" in result.output


def test_analyze_with_cones(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import json

    from sprintlab.events.synthetic import PX_PER_M, synthetic_start

    monkeypatch.chdir(tmp_path)
    seq = synthetic_start(realistic=True)
    video = write_video(
        tmp_path / "c.mp4", constant(60, len(seq)), frame=checkerboard(720, 1280, 16)
    )
    seq.to_parquet(tmp_path / "data/derived/c.keypoints.parquet")
    cones = tmp_path / "cones.json"
    cones.write_text(
        json.dumps(
            {"cones": [{"x": 100, "y": 430, "distance_m": 0},
                       {"x": 100 + 5 * PX_PER_M, "y": 430, "distance_m": 5}]}
        )
    )  # fmt: skip
    result = runner.invoke(app, ["analyze", str(video), "--no-video", "--cones", str(cones)])
    assert result.exit_code == 0, result.output
    report = json.loads((tmp_path / "data/derived/c/report.json").read_text())
    assert report["scale"]["method"] == "cones_no_depth"
    same = tmp_path / "same.json"  # valid JSON, unusable cones: analysed without them
    same.write_text(json.dumps({"cones": [{"x": x, "y": 1, "distance_m": 2} for x in (1, 9)]}))
    result = runner.invoke(app, ["analyze", str(video), "--no-video", "--cones", str(same)])
    assert result.exit_code == 0, result.output
    report = json.loads((tmp_path / "data/derived/c/report.json").read_text())
    assert report["scale"] is None
    assert "calibration_failed" in {r["code"] for r in report["reasons"]}
    bad = tmp_path / "bad.json"
    bad.write_text('{"cones": []}')
    result = runner.invoke(app, ["analyze", str(video), "--no-video", "--cones", str(bad)])
    assert result.exit_code != 0
