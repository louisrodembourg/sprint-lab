import csv
import json
from pathlib import Path

import numpy as np
import pytest

from sprintlab.annotation.cvat import export_preannotations, select_frames
from sprintlab.io.keypoints import PoseSequence
from sprintlab.io.video import read_timestamps, to_upright
from sprintlab.pose.runner import run_pose
from sprintlab.render import draw_pose, render_overlay
from tests.fakes import FakePoseModel, pose_sequence
from tests.synthetic_video import constant, write_video


def test_run_pose_uses_frame_timestamps_and_records_provenance(tmp_path: Path) -> None:
    intervals = [1 / 60] * 10 + [1 / 30] + [1 / 60] * 8
    video = write_video(tmp_path / "v.mp4", intervals)
    seq = run_pose(video, FakePoseModel())
    assert len(seq) == 20
    np.testing.assert_allclose(seq.t, read_timestamps(video))
    assert seq.detected.all()
    assert seq.meta["model"] == "fake"
    assert seq.meta["image_size"] == [320, 180]


def test_run_pose_selects_the_athlete_in_real_time_for_slow_motion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Limb speed thresholds are in real seconds: a slow motion must not look 8x slower.
    import sprintlab.pose.runner as runner

    seen: list[list[float]] = []
    real_select = runner.select_athlete

    def spy(per_frame, times, image_size=None):  # type: ignore[no-untyped-def]
        seen.append(list(times))
        return real_select(per_frame, times, image_size)

    monkeypatch.setattr(runner, "select_athlete", spy)
    video = write_video(tmp_path / "v.mp4", constant(30, 6))
    seq = run_pose(video, FakePoseModel(), time_scale=1 / 8, every_frame=True)
    np.testing.assert_allclose(seen[0], np.asarray(read_timestamps(video)) / 8)
    np.testing.assert_allclose(seq.t, read_timestamps(video))  # returned times stay video time
    assert seq.meta["selection_time_scale"] == pytest.approx(1 / 8)


def test_run_pose_feeds_upright_images(tmp_path: Path) -> None:
    video = write_video(tmp_path / "portrait.mp4", constant(60, 5), rotation_deg=90)
    model = FakePoseModel()
    seq = run_pose(video, model)
    assert model.shapes[0][:2] == (320, 180)  # rotated: height 320, width 180
    assert seq.meta["image_size"] == [180, 320]


def test_to_upright_rotates_counter_clockwise() -> None:
    img = np.arange(6, dtype=np.uint8).reshape(2, 3)
    np.testing.assert_array_equal(to_upright(img, 90), np.rot90(img))
    np.testing.assert_array_equal(to_upright(img, 0), img)
    with pytest.raises(ValueError, match="rotation"):
        to_upright(img, 45)


def test_draw_pose_skips_low_confidence() -> None:
    seq = pose_sequence(n=1, missing=())
    img = np.zeros((200, 200, 3), dtype=np.uint8)
    drawn = draw_pose(img, seq.xy[0], seq.conf[0], seq.keypoint_names)
    assert (drawn != img).any()
    hidden = draw_pose(img, seq.xy[0], np.zeros_like(seq.conf[0]), seq.keypoint_names)
    assert not (hidden != img).any()


def test_render_overlay_keeps_frames_and_timestamps(tmp_path: Path) -> None:
    intervals = [1 / 60] * 5 + [1 / 30] + [1 / 60] * 3
    video = write_video(tmp_path / "v.mp4", intervals)
    poses = pose_sequence(n=10, t=read_timestamps(video))
    out = render_overlay(video, poses, tmp_path / "overlay.mp4")
    np.testing.assert_allclose(read_timestamps(out), read_timestamps(video), atol=1e-4)


def test_select_frames_spreads_over_detected_frames() -> None:
    seq = pose_sequence(n=20, missing=(0, 1, 2))
    frames = select_frames(seq, 4)
    assert frames[0] == 3
    assert frames[-1] == 19
    assert len(frames) == 4
    assert select_frames(seq, 100) == list(range(3, 20))
    assert select_frames(seq, 0) == []


def test_export_preannotations_writes_valid_coco(tmp_path: Path) -> None:
    video = write_video(tmp_path / "clip.mp4", constant(60, 10))
    seq = pose_sequence(n=10, missing=(0,))
    seq.conf[5, 13] = 0.1  # low-confidence left knee -> exported as unlabelled
    ann = export_preannotations([(video, seq)], tmp_path / "ds", frames_per_clip=5)
    coco = json.loads(ann.read_text())
    assert len(coco["images"]) == len(coco["annotations"]) == 5
    cat = coco["categories"][0]
    assert len(cat["keypoints"]) == 26
    assert min(min(link) for link in cat["skeleton"]) == 1  # 1-based
    for a in coco["annotations"]:
        assert len(a["keypoints"]) == 3 * 26
    by_image = {img["id"]: img["file_name"] for img in coco["images"]}
    knee = {by_image[a["image_id"]]: a["keypoints"][13 * 3 + 2] for a in coco["annotations"]}
    assert knee.get("c00_clip_f00005.jpg", 2) == 0
    assert all((tmp_path / "ds" / "images" / f).exists() for f in by_image.values())
    with (tmp_path / "ds" / "frames.csv").open() as fh:
        rows = list(csv.DictReader(fh))
    assert {r["video"] for r in rows} == {"clip.mp4"}
    assert len(rows) == 5


def test_export_keeps_clips_with_same_name_apart(tmp_path: Path) -> None:
    (tmp_path / "day1").mkdir()
    (tmp_path / "day2").mkdir()
    a = write_video(tmp_path / "day1" / "IMG_1.mp4", constant(60, 4))
    b = write_video(tmp_path / "day2" / "IMG_1.mp4", constant(60, 4))
    ann = export_preannotations(
        [(a, pose_sequence(n=4, missing=())), (b, pose_sequence(n=4, missing=()))],
        tmp_path / "ds",
        frames_per_clip=2,
    )
    names = [img["file_name"] for img in json.loads(ann.read_text())["images"]]
    assert len(names) == len(set(names)) == 4


def test_export_and_render_refuse_misaligned_keypoints(tmp_path: Path) -> None:
    video = write_video(tmp_path / "clip.mp4", constant(60, 6))
    with pytest.raises(ValueError, match="do not match"):
        export_preannotations([(video, pose_sequence(n=5))], tmp_path / "ds")
    with pytest.raises(ValueError, match="do not match"):
        render_overlay(video, pose_sequence(n=5), tmp_path / "o.mp4")


def test_export_rejects_mixed_keypoint_sets(tmp_path: Path) -> None:
    video = write_video(tmp_path / "clip.mp4", constant(60, 4))
    a = pose_sequence(n=4)
    b = pose_sequence(n=4)
    b = PoseSequence(b.frame, b.t, b.xy[:, :2], b.conf[:, :2], b.bbox, b.keypoint_names[:2])
    with pytest.raises(ValueError, match="keypoint set"):
        export_preannotations([(video, a), (video, b)], tmp_path / "ds")
