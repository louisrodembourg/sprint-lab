"""Real RTMPose inference. Downloads ~150 MB of weights: run with SPRINTLAB_INTEGRATION=1."""

import os
from pathlib import Path

import pytest

from tests.synthetic_video import constant, write_video

pytestmark = pytest.mark.skipif(
    os.environ.get("SPRINTLAB_INTEGRATION") != "1", reason="set SPRINTLAB_INTEGRATION=1"
)


def test_rtmpose_runs_end_to_end(tmp_path: Path) -> None:
    from sprintlab.pose.rtmpose import RTMPoseHalpe26
    from sprintlab.pose.runner import run_pose

    model = RTMPoseHalpe26(size="m")
    assert len(model.keypoint_names) == 26
    assert model.provenance["pose_weights_sha256"].startswith("55b81170")
    # A synthetic board contains no person: the pipeline must run and report no detection.
    seq = run_pose(write_video(tmp_path / "empty.mp4", constant(60, 5)), model)
    assert len(seq) == 5
    assert not seq.detected.any()
