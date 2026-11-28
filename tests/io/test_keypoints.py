import json
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

import sprintlab
from sprintlab.io.keypoints import PoseSequence, check_alignment
from tests.fakes import pose_sequence
from tests.synthetic_video import constant, write_video


def test_parquet_round_trip_keeps_missing_frames(tmp_path: Path) -> None:
    seq = pose_sequence(n=12, missing=(3, 4))
    back = PoseSequence.from_parquet(seq.to_parquet(tmp_path / "k.parquet"))
    np.testing.assert_array_equal(back.frame, seq.frame)
    np.testing.assert_allclose(back.t, seq.t)
    np.testing.assert_allclose(back.xy, seq.xy, equal_nan=True)
    np.testing.assert_allclose(back.conf, seq.conf)
    np.testing.assert_allclose(back.bbox, seq.bbox, equal_nan=True)
    assert back.keypoint_names == seq.keypoint_names
    assert back.meta == {"model": "fake"}  # version stamps are not carried over
    assert list(back.detected) == [i not in (3, 4) for i in range(12)]
    np.testing.assert_allclose(back.keypoint("left_knee"), seq.xy[:, 13], equal_nan=True)


def test_resaving_stamps_current_version(tmp_path: Path) -> None:
    path = pose_sequence().to_parquet(tmp_path / "k.parquet")
    table = pq.read_table(path)
    meta = json.loads(table.schema.metadata[b"sprintlab"])
    meta["sprintlab"] = "0.0.1-old"
    pq.write_table(table.replace_schema_metadata({b"sprintlab": json.dumps(meta).encode()}), path)
    resaved = PoseSequence.from_parquet(path).to_parquet(tmp_path / "k2.parquet")
    meta2 = json.loads(pq.read_table(resaved).schema.metadata[b"sprintlab"])
    assert meta2["sprintlab"] == sprintlab.__version__


def test_reordered_rows_are_rejected(tmp_path: Path) -> None:
    path = pose_sequence(n=4, missing=()).to_parquet(tmp_path / "k.parquet")
    table = pq.read_table(path)
    order = list(range(table.num_rows))
    order[26], order[27] = order[27], order[26]  # swap two keypoints of frame 1 only
    pq.write_table(table.take(order), path)
    with pytest.raises(ValueError, match="frame-major"):
        PoseSequence.from_parquet(path)


def test_alignment_check_detects_other_video(tmp_path: Path) -> None:
    video = write_video(tmp_path / "v.mp4", constant(60, 8))
    check_alignment(video, pose_sequence(n=8))
    with pytest.raises(ValueError, match="do not match"):
        check_alignment(video, pose_sequence(n=7))
    with pytest.raises(ValueError, match="do not match"):
        check_alignment(video, pose_sequence(n=8, t=np.arange(8) / 30.0))


def test_shapes_are_validated() -> None:
    seq = pose_sequence(n=5)
    with pytest.raises(ValueError, match="conf"):
        PoseSequence(seq.frame, seq.t, seq.xy, seq.conf[:, :3], seq.bbox, seq.keypoint_names)


def test_foreign_parquet_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "other.parquet"
    pq.write_table(pa.table({"a": [1]}), path)
    with pytest.raises(ValueError, match="not a Sprint Lab"):
        PoseSequence.from_parquet(path)
