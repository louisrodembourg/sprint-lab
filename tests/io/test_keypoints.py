from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from sprintlab.io.keypoints import PoseSequence
from tests.fakes import pose_sequence


def test_parquet_round_trip_keeps_missing_frames(tmp_path: Path) -> None:
    seq = pose_sequence(n=12, missing=(3, 4))
    back = PoseSequence.from_parquet(seq.to_parquet(tmp_path / "k.parquet"))
    np.testing.assert_array_equal(back.frame, seq.frame)
    np.testing.assert_allclose(back.t, seq.t)
    np.testing.assert_allclose(back.xy, seq.xy, equal_nan=True)
    np.testing.assert_allclose(back.conf, seq.conf)
    np.testing.assert_allclose(back.bbox, seq.bbox, equal_nan=True)
    assert back.keypoint_names == seq.keypoint_names
    assert back.meta["model"] == "fake"
    assert back.meta["schema_version"] == 1
    assert list(back.detected) == [i not in (3, 4) for i in range(12)]
    np.testing.assert_allclose(back.keypoint("left_knee"), seq.xy[:, 13], equal_nan=True)


def test_shapes_are_validated() -> None:
    seq = pose_sequence(n=5)
    with pytest.raises(ValueError, match="conf"):
        PoseSequence(seq.frame, seq.t, seq.xy, seq.conf[:, :3], seq.bbox, seq.keypoint_names)


def test_foreign_parquet_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "other.parquet"
    pq.write_table(pa.table({"a": [1]}), path)
    with pytest.raises(ValueError, match="not a Sprint Lab"):
        PoseSequence.from_parquet(path)
