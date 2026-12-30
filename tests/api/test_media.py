from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sprintlab.io.keypoints import PoseSequence
from sprintlab.io.video import read_timestamps
from sprintlab_api.config import Settings
from sprintlab_api.openapi import OPENAPI_PATH, openapi_json
from tests.api.helpers import make_client, new_session, upload, worker


@pytest.fixture(scope="module")
def analysed(
    tmp_path_factory: pytest.TempPathFactory, video: bytes
) -> Iterator[tuple[TestClient, Settings, int]]:
    """One clip uploaded and analysed (fake pose model) shared by the read-only tests."""
    settings = Settings(data_dir=tmp_path_factory.mktemp("app"), max_upload_mb=5)
    with make_client(settings) as client:
        clip = upload(client, new_session(client), video).json()
        worker(client).join()
        yield client, settings, clip["id"]


def test_browser_video_supports_range_requests(analysed: tuple[TestClient, Settings, int]) -> None:
    client, settings, clip_id = analysed
    full = client.get(f"/api/clips/{clip_id}/video")
    assert full.status_code == 200
    assert full.headers["content-type"] == "video/mp4"
    assert full.headers["accept-ranges"] == "bytes"
    part = client.get(f"/api/clips/{clip_id}/video", headers={"Range": "bytes=0-99"})
    assert part.status_code == 206
    assert part.content == full.content[:100]
    proxy = settings.clip_dir(clip_id) / "proxy.mp4"
    source = settings.clip_dir(clip_id) / "source.mp4"
    assert list(read_timestamps(proxy)) == pytest.approx(list(read_timestamps(source)), abs=1e-4)
    assert client.get("/api/clips/999/video").status_code == 404


def test_keypoints_track_matches_the_clip(analysed: tuple[TestClient, Settings, int]) -> None:
    client, settings, clip_id = analysed
    track = client.get(f"/api/clips/{clip_id}/keypoints").json()
    raw = PoseSequence.from_parquet(settings.clip_dir(clip_id) / "keypoints.parquet")
    assert (track["width"], track["height"]) == (1280, 720)
    assert track["t"] == pytest.approx(list(raw.t), abs=1e-6)
    assert len(track["xy"]) == len(raw)
    assert all(len(frame) == len(track["names"]) for frame in track["xy"])
    assert ["left_hip", "left_knee"] in track["links"]
    assert track["sides"]["left_knee"] == "left"
    assert track["sides"]["nose"] == "center"
    x, y = track["xy"][10][track["names"].index("left_knee")]
    assert 0 <= x <= 1280
    assert 0 <= y <= 720
    assert client.get("/api/clips/999/keypoints").status_code == 404


def test_catalog_gives_references_for_the_start_type(client: TestClient) -> None:
    blocks = {e["metric_id"]: e for e in client.get("/api/catalog").json()}
    three = {e["metric_id"]: e for e in client.get("/api/catalog?start_type=three_point").json()}
    assert blocks.keys() == three.keys()
    set_metrics = [m for m, e in blocks.items() if e["phase"] == "set" and e["reference"]]
    assert set_metrics, "block-start set-position norms exist"
    native = {"set_front_knee_angle", "set_rear_knee_angle"}  # Dallaire 2023, three-point
    for m in native:
        assert three[m]["reference"]["start_types"] == ["three_point"]
        assert not three[m]["transferred"]
    # Other set angles: no three-point reference, not compared (ADR 0007).
    assert all(three[m]["reference"] is None for m in set(set_metrics) - native)
    moved = [m for m, e in three.items() if e["transferred"]]
    assert moved
    assert all(three[m]["phase"].startswith("step_") or m == "single_leg_push_time" for m in moved)
    # Later steps: block-start references; push and contacts 1-2: the no-block crouch start.
    assert (
        three["contact_time_3"]["reference"]["mean"]
        == blocks["contact_time_3"]["reference"]["mean"]
    )
    assert three["contact_time_1"]["reference"]["start_types"] == ["crouch_no_blocks"]
    assert not any(e["transferred"] for e in blocks.values())
    assert client.get("/api/catalog?start_type=crouch").status_code == 422


def test_unreadable_upload_has_no_video_but_a_report(client: TestClient) -> None:
    clip = upload(client, new_session(client), b"not a video").json()
    worker(client).join()
    done = client.get(f"/api/clips/{clip['id']}").json()
    assert (done["status"], done["verdict"]) == ("done", "inconclusive")
    assert client.get(f"/api/clips/{clip['id']}/video").status_code == 404
    reasons = client.get(f"/api/clips/{clip['id']}/report").json()["reasons"]
    assert reasons[0]["code"] == "unreadable_video"


def test_unreadable_encode_leaves_no_partial_file(tmp_path: Path) -> None:
    from sprintlab.io.video import VideoReadError
    from sprintlab.render import make_proxy

    bad = tmp_path / "bad.mp4"
    bad.write_bytes(b"not a video")
    with pytest.raises(VideoReadError):
        make_proxy(bad, tmp_path / "proxy.mp4")
    assert list(tmp_path.iterdir()) == [bad]


def test_openapi_command_writes_the_schema(tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from sprintlab.cli import app

    out = tmp_path / "openapi.json"
    assert CliRunner().invoke(app, ["openapi", "--out", str(out)]).exit_code == 0
    assert out.read_text(encoding="utf-8") == openapi_json()


def test_openapi_file_is_up_to_date() -> None:
    assert OPENAPI_PATH.read_text(encoding="utf-8") == openapi_json(), (
        "docs/api/openapi.json is stale: run `uv run sprintlab openapi`"
    )
