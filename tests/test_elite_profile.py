from pathlib import Path

import pytest

from sprintlab.elite import ClipMetadata
from sprintlab.elite_profile import (
    EliteProfile,
    ProfileEntry,
    build_profile,
    load_profile,
    markdown_table,
    references,
    write_profile,
)
from sprintlab.metrics.core import MetricValue
from sprintlab.report.model import Report


def clip(
    athlete: str,
    usage: str = "full",
    start: str = "three_point",
    confidence: float = 0.9,
    uncertainty: float | None = None,
    **values: float,
):
    meta = ClipMetadata(
        clip_id=f"{athlete}-c",
        athlete=athlete,
        sex="M",
        start_type=start,  # type: ignore[arg-type]
        video="c.mp4",
        playback_fps=30,
        time_scale=0.125,
        usage=usage,  # type: ignore[arg-type]
        analysed_at="2026-11-30",
    )
    report = Report(generated_at="", sprintlab_version="", video="c.mp4", verdict="ok")
    report.pose = {"model": "rtmpose-m-halpe26"}
    report.metrics = [
        MetricValue(
            metric_id=k,
            value=v,
            unit="s" if k.startswith("contact") else "deg",
            confidence=confidence,
            uncertainty=uncertainty,
        )
        for k, v in values.items()
    ]
    return meta, report


def test_each_athlete_counts_once_and_unreliable_times_are_left_out() -> None:
    clips = [
        clip(f"a{i}", set_front_knee_angle=90 + i, contact_time_1=0.17 + i / 100) for i in range(5)
    ]
    # a0 filmed three times: one athlete, the median of the clips
    clips += [clip("a0", set_front_knee_angle=200), clip("a0", set_front_knee_angle=100)]
    # angles from a posture-only clip count, its durations do not; rejected clips never count
    clips += [clip("p", usage="posture_only", set_front_knee_angle=95, contact_time_1=1.5)]
    clips += [clip("r", usage="rejected", set_front_knee_angle=10, contact_time_1=0.01)]
    profile = build_profile(clips)
    by_id = {e.metric_id: e for e in profile.entries}
    knee = by_id["set_front_knee_angle"]
    assert (knee.n_athletes, knee.n_clips) == (6, 8)
    assert knee.median == pytest.approx(93.5)  # 91..95 and a0 = median(90, 200, 100) = 100
    contact = by_id["contact_time_1"]
    assert contact.n_athletes == 5  # p (posture only) excluded for durations
    assert contact.median == pytest.approx(0.19)
    assert contact.sd == pytest.approx(1.4826 * 0.01, abs=1e-4)
    assert profile.pose_models == ["rtmpose-m-halpe26"]


def test_one_athlete_spelled_twice_counts_once_and_weak_values_are_left_out() -> None:
    clips = [clip(f"a{i}", set_front_knee_angle=90 + i) for i in range(4)]
    clips += [clip("A0", set_front_knee_angle=120), clip(" a0 ", set_front_knee_angle=110)]
    assert build_profile(clips).entries == []  # still 4 athletes, not 5 or 6
    clips = [clip(f"a{i}", set_front_knee_angle=90 + i) for i in range(4)]
    clips.append(clip("hidden", confidence=0.1, set_front_knee_angle=140))
    assert build_profile(clips).entries == []  # a low-confidence value is not an athlete


def test_tied_frame_times_keep_a_spread() -> None:
    times = [0.175, 0.175, 0.175, 0.1833, 0.1667]
    clips = [clip(f"a{i}", uncertainty=0.004, contact_time_1=t) for i, t in enumerate(times)]
    (entry,) = build_profile(clips).entries
    assert entry.sd == pytest.approx(0.004)  # MAD = 0, floored at the measurement uncertainty


def test_a_broken_profile_file_is_ignored(tmp_path: Path) -> None:
    bad = tmp_path / "p.json"
    bad.write_text("<<<<<<< merge conflict")
    assert load_profile(bad) is None


def test_fewer_than_five_athletes_publish_nothing() -> None:
    clips = [clip(f"a{i}", set_front_knee_angle=90 + i) for i in range(4)]
    assert build_profile(clips).entries == []
    same = [clip(f"a{i}", set_front_knee_angle=90) for i in range(6)]
    assert build_profile(same).entries == []  # no spread: nothing to compare against
    assert "No metric has 5 usable athletes" in markdown_table(build_profile(clips))


def _profile() -> EliteProfile:
    entries = [
        ProfileEntry(
            metric_id=m,
            start_type="three_point",
            unit=u,
            median=v,
            sd=sd,
            n_athletes=6,
            n_clips=9,
        )
        for m, u, v, sd in [
            ("set_trunk_angle", "deg", -15.0, 6.0),
            ("contact_time_1", "s", 0.18, 0.015),
        ]
    ]
    return EliteProfile(generated_at="2026-11-30", entries=entries)


def test_video_profile_only_fills_what_the_literature_lacks() -> None:
    norms, moved, from_video = references("three_point", profile=_profile())
    assert from_video == {"set_trunk_angle"}
    assert norms["set_trunk_angle"][0].population.cohort == "video_library"
    assert norms["set_trunk_angle"][0].reliability == "low"
    # contact 1 has a literature proxy (no-block crouch start): the video does not replace it
    assert norms["contact_time_1"][0].population.cohort != "video_library"
    # set_front_knee_angle has a published three-point reference (Dallaire 2023): no video profile
    assert norms["set_front_knee_angle"][0].population.cohort == "ULaval-football-2023"
    assert "contact_time_1" in moved
    blocks, _, none = references("blocks", profile=_profile())
    assert none == set()  # three-point profile never used for a block start
    assert blocks["set_trunk_angle"][0].start_type == "blocks"


def test_profile_round_trip(tmp_path: Path) -> None:
    write_profile(_profile(), tmp_path / "p.json", tmp_path / "p.md")
    loaded = load_profile(tmp_path / "p.json")
    assert loaded is not None
    assert loaded.entries == _profile().entries
    assert (
        "| set_trunk_angle | three_point | -15 deg | 6 | 6 | 9 |" in (tmp_path / "p.md").read_text()
    )
    assert load_profile(tmp_path / "missing.json") is None


def test_analysis_uses_the_video_profile(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from sprintlab import elite_profile
    from sprintlab.analyze import analyze
    from sprintlab.events.synthetic import synthetic_start
    from tests.synthetic_video import checkerboard, constant, write_video

    seq = synthetic_start(realistic=True)
    video = write_video(
        tmp_path / "v.mp4", constant(60, len(seq)), frame=checkerboard(720, 1280, 16)
    )
    keypoints = seq.to_parquet(tmp_path / "v.parquet")
    monkeypatch.setattr(elite_profile, "load_profile", _profile)
    report = analyze(
        video, tmp_path / "out", keypoints=keypoints, start_type="three_point", render=False
    )
    compared = {c.metric.metric_id: c for c in report.comparisons}
    assert compared["set_trunk_angle"].reference.norm_ids == (
        "set_trunk_angle__video_library_three_point",
    )
    assert any(
        r.code == "video_reference" and "set_trunk_angle" in r.detail for r in report.reasons
    )


def test_cli_writes_nothing_without_enough_athletes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from typer.testing import CliRunner

    from sprintlab import elite_profile
    from sprintlab.cli import app

    monkeypatch.setattr(
        elite_profile, "library_reports", lambda: [clip("a", set_front_knee_angle=90)]
    )
    written: list[object] = []
    monkeypatch.setattr(elite_profile, "write_profile", lambda *a: written.append(a))
    result = CliRunner().invoke(app, ["elite-profile"])
    assert result.exit_code == 0, result.output
    assert "1 clips, 1 usable athletes" in result.output
    assert "nothing written" in result.output
    assert written == []
    assert CliRunner().invoke(app, ["elite-profile", "--min-athletes", "3"]).exit_code != 0
