import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from sprintlab.elite import ClipMetadata, ingest, library, slugify, verdict
from sprintlab.report.model import Reason, Report
from tests.test_slow_motion import CAPTURE, slowmo  # noqa: F401  (fixture)


def _report(*codes: str, events: bool = True) -> Report:
    r = Report(generated_at="", sprintlab_version="", video="v.mp4", verdict="ok")
    r.reasons = [Reason(code=c, en=c, fr=c) for c in codes]
    if events:
        from tests.metrics.test_metrics import pose, sequence
        from tests.report.test_report import synthetic_events

        r.events = synthetic_events(
            sequence([pose(1, -19, {"left": 100, "right": 60}, {"left": 30, "right": 20})] * 5)
        )
    return r


def test_verdicts() -> None:
    assert verdict(_report(), capture_known=True) == ("full", [])
    usage, why = verdict(_report(), capture_known=False)
    assert usage == "posture_only"
    assert "not real times" in why[0]
    assert verdict(_report("camera_unverified"), capture_known=True)[0] == "posture_only"
    assert verdict(_report("camera_moved", "qc_warn"), capture_known=True) == (
        "rejected",
        ["camera_moved"],
    )
    assert verdict(_report(events=False), capture_known=True)[0] == "rejected"


def test_slugify() -> None:
    assert slugify("Noah Lyles") == "noah-lyles"
    assert slugify("Christophe Lemaître") == "christophe-lemaitre"
    with pytest.raises(ValueError, match="identifier"):
        slugify("—")


def test_ingest_slow_motion_clip(slowmo: tuple[Path, Path], tmp_path: Path) -> None:  # noqa: F811
    video, keypoints = slowmo
    meta = ingest(
        video,
        athlete="Test Sprinter",
        sex="M",
        start_type="blocks",
        capture_fps=CAPTURE,
        capture_fps_check="synthetic clip written at 240 fps",
        root=tmp_path,
        keypoints=keypoints,
    )
    assert meta.usage == "full", meta.usage_reasons
    assert meta.time_scale == pytest.approx(30 / 240)
    folder = tmp_path / "test-sprinter" / "test-sprinter-slowmo"
    assert (folder / "report.json").exists()
    assert json.loads((folder / "meta.json").read_text())["capture_fps"] == CAPTURE
    assert [m.clip_id for m in library(tmp_path)] == [meta.clip_id]

    unknown = ingest(
        video, athlete="Other", sex="F", start_type="blocks", root=tmp_path, keypoints=keypoints
    )
    assert unknown.usage in {"posture_only", "rejected"}  # never "full" without the capture rate


def test_capture_rate_needs_a_check_and_must_be_plausible(
    slowmo: tuple[Path, Path],  # noqa: F811
    tmp_path: Path,
) -> None:
    video, _ = slowmo
    with pytest.raises(ValueError, match="verified"):
        ingest(video, athlete="A", sex="M", start_type="blocks", capture_fps=240, root=tmp_path)
    with pytest.raises(ValueError, match="below"):
        ingest(
            video,
            athlete="A",
            sex="M",
            start_type="blocks",
            capture_fps=10,
            capture_fps_check="x",
            root=tmp_path,
        )


def test_cli_lists_the_library(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from sprintlab import elite
    from sprintlab.cli import app

    folder = tmp_path / "a" / "a-clip"
    folder.mkdir(parents=True)
    meta = ClipMetadata(
        clip_id="a-clip",
        athlete="A",
        sex="M",
        start_type="blocks",
        video="clip.mp4",
        playback_fps=30,
        time_scale=1,
        usage="posture_only",
        analysed_at="2026-11-30",
    )
    (folder / "meta.json").write_text(meta.model_dump_json())
    monkeypatch.setattr(elite, "ELITE_DIR", tmp_path)
    monkeypatch.setattr(elite.library, "__defaults__", (tmp_path,))
    result = CliRunner().invoke(app, ["elite-list"])
    assert result.exit_code == 0, result.output
    assert "a-clip" in result.output
    assert "1 clips, 1 usable athletes" in result.output
