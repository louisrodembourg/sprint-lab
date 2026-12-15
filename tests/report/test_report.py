from pathlib import Path

import numpy as np
import pytest

from sprintlab.analyze import analyze
from sprintlab.events.synthetic import synthetic_start
from sprintlab.io.keypoints import PoseSequence
from sprintlab.report.curves import angle_curves
from sprintlab.report.html import TOP_CARDS, render_html
from sprintlab.report.model import Report
from sprintlab.report.svg import line_chart
from tests.fakes import pose_sequence
from tests.metrics.test_metrics import pose, sequence
from tests.synthetic_video import checkerboard, constant, write_video


@pytest.fixture(scope="module")
def clip(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    """A protocol-compliant synthetic video and the matching keypoints of a block start."""
    root = tmp_path_factory.mktemp("clip")
    seq = synthetic_start(realistic=True)
    video = write_video(
        root / "start.mp4", constant(60, len(seq)), frame=checkerboard(720, 1280, 16), audio=True
    )
    return video, seq.to_parquet(root / "start.keypoints.parquet")


@pytest.fixture(scope="module")
def report(clip: tuple[Path, Path], tmp_path_factory: pytest.TempPathFactory) -> Report:
    video, keypoints = clip
    out = tmp_path_factory.mktemp("out")
    return analyze(video, out, keypoints=keypoints, lang="en", render=True)


def test_analysis_produces_ranked_advice_and_all_files(report: Report, tmp_path: Path) -> None:
    assert report.verdict == "ok"
    assert report.advice, "the synthetic athlete is far from the elite set position"
    priorities = [a.priority for a in report.advice]
    assert priorities == sorted(priorities, reverse=True)
    assert [a.rank for a in report.advice] == list(range(1, len(report.advice) + 1))
    assert all(
        c.significant
        for c in report.comparisons
        if c.metric.metric_id in {a.metric_id for a in report.advice}
    )
    assert report.files == {"video": "annotated.mp4", "json": "report.json", "html": "report.html"}
    assert {c.curve_id for c in report.curves} == {"trunk", "front_knee", "rear_knee"}
    assert report.events is not None
    assert len(report.events.contacts) == 4


def test_report_files_round_trip(report: Report, clip: tuple[Path, Path], tmp_path: Path) -> None:
    video, keypoints = clip
    analyze(video, tmp_path, keypoints=keypoints, render=False)
    loaded = Report.load(tmp_path / "report.json")
    assert loaded.advice == report.advice
    html = (tmp_path / "report.html").read_text()
    assert html.startswith("<!doctype html>")
    assert 'lang="fr"' in html
    assert "Priorités" in html
    assert "<svg" in html
    assert not (tmp_path / "annotated.mp4").exists()


def test_html_shows_the_calculation_and_caps_the_cards(report: Report) -> None:
    html = render_html(report, "en")
    assert html.count('<article class="card">') == min(TOP_CARDS, len(report.advice))
    assert "min(|z|, 3) \u00d7 importance \u00d7 confidence" in html
    assert "evidence level C" in html
    if len(report.advice) > TOP_CARDS:
        assert "Other significant deviations" in html


def test_html_escapes_untrusted_text(report: Report) -> None:
    evil = report.model_copy(update={"video": "<script>alert(1)</script>.mp4"})
    html = render_html(evil, "en")
    assert "<script>alert(1)" not in html
    assert "&lt;script&gt;alert(1)" in html


def test_curves_recover_known_angles() -> None:
    frames = [
        pose(1, trunk=-19, thighs={"left": 100, "right": 60}, shanks={"left": 30, "right": 20})
    ] * 30
    seq = sequence(frames)
    events = synthetic_events(seq)
    curves = {c.curve_id: c for c in angle_curves(seq, events)}
    assert np.allclose([v for v in curves["trunk"].values if v is not None], -19, atol=0.01)
    # knee joint angle = 180 - (thigh - shank) for this construction
    assert np.allclose(curves["front_knee"].values, 180 - (100 - 30), atol=0.01)
    assert curves["front_knee"].name_fr == "Genou avant (gauche)"


def synthetic_events(seq):  # type: ignore[no-untyped-def]
    from sprintlab.events.model import Event, StartEvents

    return StartEvents(
        fps=60,
        direction=1,
        front_leg="left",
        body_height_px=300,
        set_window=(0.0, 0.3),
        events=[
            Event(name="first_movement", t=0.2, frame=12, uncertainty_s=0.02),
            Event(name="front_foot_off", t=0.22, frame=13, uncertainty_s=0.01),
        ],
        contacts=[],
    )


def test_close_event_labels_are_staggered() -> None:
    seq = sequence([pose(1, -19, {"left": 100, "right": 60}, {"left": 30, "right": 20})] * 30)
    events = synthetic_events(seq)
    svg = line_chart(angle_curves(seq, events), events, "en")
    ys = [part.split('y="')[1].split('"')[0] for part in svg.split('class="event-label"')[1:]]
    assert len(set(ys)) == 2  # 1st move and block exit are 20 ms apart
    assert line_chart([], events) == ""


def test_failed_quality_check_is_inconclusive(tmp_path: Path) -> None:
    video = write_video(tmp_path / "bad.mp4", constant(15, 20))
    report = analyze(video, tmp_path / "out", keypoints=tmp_path / "missing.parquet")
    assert report.verdict == "inconclusive"
    assert report.reasons
    assert all(r.code == "qc_fail" for r in report.reasons)
    assert not report.advice
    assert (tmp_path / "out/report.html").exists()


def test_unreadable_video_is_inconclusive(tmp_path: Path) -> None:
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(b"not a video")
    report = analyze(broken, tmp_path / "out")
    assert report.verdict == "inconclusive"
    assert report.reasons[0].code == "unreadable_video"


def test_clip_without_a_start_is_inconclusive(tmp_path: Path) -> None:
    n = 150
    video = write_video(tmp_path / "walk.mp4", constant(60, n), frame=checkerboard(720, 1280, 16))
    keypoints = pose_sequence(n=n, missing=()).to_parquet(tmp_path / "walk.parquet")
    report = analyze(video, tmp_path / "out", keypoints=keypoints, render=False)
    assert report.verdict == "inconclusive"
    assert any(r.code == "implausible_events" for r in report.reasons)
    assert not report.advice


def test_inconclusive_clip_still_gets_its_skeleton_video(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Seeing the detection explains an inconclusive verdict; drawing it never breaks the report."""
    n = 150
    video = write_video(tmp_path / "walk.mp4", constant(60, n), frame=checkerboard(720, 1280, 16))
    keypoints = pose_sequence(n=n, missing=()).to_parquet(tmp_path / "walk.parquet")
    report = analyze(video, tmp_path / "out", keypoints=keypoints)
    assert report.verdict == "inconclusive"
    assert report.files["video"] == "annotated.mp4"
    assert (tmp_path / "out/annotated.mp4").stat().st_size > 0

    import sprintlab.render

    def broken(*args: object, **kwargs: object) -> Path:
        raise OSError("No space left on device")

    monkeypatch.setattr(sprintlab.render, "render_overlay", broken)
    report = analyze(video, tmp_path / "out", keypoints=keypoints)  # same folder, re-run
    assert report.verdict == "inconclusive"
    assert "video" not in report.files
    assert not (tmp_path / "out/annotated.mp4").exists()  # no stale overlay of the first run
    assert any(r.code == "render_failed" and "OSError" in r.detail for r in report.reasons)
    assert (tmp_path / "out/report.json").exists()


def test_pose_model_is_used_without_keypoints(tmp_path: Path) -> None:
    from tests.fakes import FakePoseModel

    video = write_video(tmp_path / "v.mp4", constant(60, 150), frame=checkerboard(720, 1280, 16))
    model = FakePoseModel()
    report = analyze(video, tmp_path / "out", model=model, render=False)
    assert len(model.shapes) == 150
    assert (tmp_path / "out/keypoints.parquet").exists()
    assert report.pose["model"] == "fake"


def test_stale_keypoints_are_recomputed_not_a_crash(
    clip: tuple[Path, Path], tmp_path: Path
) -> None:
    from tests.fakes import FakePoseModel

    video, _ = clip
    stale = pose_sequence(n=20).to_parquet(tmp_path / "stale.parquet")  # another clip's keypoints
    model = FakePoseModel()
    report = analyze(video, tmp_path / "out", model=model, keypoints=stale, render=False)
    assert any(r.code == "stale_keypoints" for r in report.reasons)
    assert len(model.shapes) > 0  # pose recomputed on the actual video
    assert (tmp_path / "out/report.html").exists()


def test_rear_foot_leaving_after_the_front_foot_is_implausible() -> None:
    from sprintlab.analyze import implausible_events
    from sprintlab.events.model import Event

    seq = sequence([pose(1, -19, {"left": 100, "right": 60}, {"left": 30, "right": 20})] * 30)
    events = synthetic_events(seq).model_copy(update={"set_window": (0.0, 1.0)})
    assert implausible_events(events) == []
    late_rear = Event(name="rear_foot_off", t=0.3, frame=18, uncertainty_s=0.01)
    swapped = events.model_copy(update={"events": [*events.events, late_rear]})
    assert any("rear foot" in r for r in implausible_events(swapped))


def test_too_few_metrics_gives_values_but_no_comparison(
    clip: tuple[Path, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sprintlab.analyze as analysis

    video, keypoints = clip
    monkeypatch.setattr(analysis, "MIN_MEDIAN_CONFIDENCE", 0.99)
    report = analysis.analyze(video, tmp_path, keypoints=keypoints, render=False)
    assert report.verdict == "inconclusive"
    assert report.reasons[-1].code == "few_metrics"
    assert report.metrics
    assert not report.comparisons
    assert not report.advice
    html = (tmp_path / "report.html").read_text()
    assert "significatif" not in html
    assert "Trop peu de métriques fiables" in html


def test_french_report_has_no_english_labels(report: Report) -> None:
    html = render_html(report, "fr")
    for english in (" SD ", "worse side", "off target", "first_movement", ">frame<", ">side<"):
        assert english not in html, english
    assert "premier mouvement" in html
    assert " ET" in html
    assert "fiabilité de la norme" in html


def test_three_point_start_is_not_compared_with_block_set_positions(
    clip: tuple[Path, Path], tmp_path: Path
) -> None:
    video, keypoints = clip
    report = analyze(video, tmp_path, keypoints=keypoints, start_type="three_point", render=False)
    assert report.start_type == "three_point"
    assert any(r.code == "block_references" for r in report.reasons)
    compared = {c.metric.metric_id for c in report.comparisons}
    assert compared
    # Set position: only the knees have a three-point reference (Dallaire 2023), never blocks.
    assert {m for m in compared if m.startswith("set_")} <= {
        "set_front_knee_angle",
        "set_rear_knee_angle",
    }
    by_ref = {c.metric.metric_id: c.reference.start_types for c in report.comparisons}
    assert all(by_ref[m] == ("three_point",) for m in compared if m.startswith("set_"))
    # Push: compared with the no-block crouch start reference, not the block-start one.
    by_id = {c.metric.metric_id: c for c in report.comparisons}
    push = by_id.get("single_leg_push_time")
    assert push is not None, "single-leg push should be compared with the no-block reference"
    assert push.reference.start_types == ("crouch_no_blocks",)
    for a in report.advice:  # native references at full weight, borrowed ones at half weight
        assert a.transfer_weight == (1.0 if "three_point" in a.reference_start_types else 0.5)
    assert any(m.metric_id.startswith("set_") and m.value is not None for m in report.metrics)
    html = (tmp_path / "report.html").read_text()
    assert "départ trois appuis" in html
    assert "autre type de départ" in html


def test_report_records_a_fixed_camera(report: Report) -> None:
    assert report.camera is not None
    assert report.camera.verified
    assert not report.camera.moved
    assert "camera_motion" in render_html(report, "en")


def test_panning_camera_is_inconclusive_with_the_real_reason(
    clip: tuple[Path, Path], tmp_path: Path
) -> None:
    """A hand-held clip once gave "set held 0.03 s": the reason must be the moving camera. A camera
    following the runner (20 px per frame) loses the reference background: it cannot be
    stabilised (ADR 0017), so the clip stays inconclusive."""
    from tests.synthetic_video import texture

    _, keypoints = clip
    n = len(PoseSequence.from_parquet(keypoints))
    world = texture(720, 1280 + 20 * n, seed=3)
    frames = [world[:, 20 * k : 20 * k + 1280] for k in range(n)]
    video = write_video(tmp_path / "pan.mp4", constant(60, n), frames=frames)
    report = analyze(video, tmp_path / "out", keypoints=keypoints, render=False)
    assert report.verdict == "inconclusive"
    assert report.reasons[-1].code == "camera_moved"
    assert report.camera is not None
    assert report.camera.moved
    assert not report.camera.stabilised
    assert "not stabilised" in report.reasons[-1].detail
    assert report.events is None
    html = (tmp_path / "out/report.html").read_text()
    assert "La caméra a bougé" in html
