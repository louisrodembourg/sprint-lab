from pathlib import Path

import pytest

from sprintlab.elite import ClipMetadata, ingest
from sprintlab_api.config import Settings
from tests.api.helpers import make_client
from tests.test_slow_motion import CAPTURE, PLAYBACK, slowmo  # noqa: F401  (fixture)


@pytest.fixture(scope="module")
def library_dir(slowmo: tuple[Path, Path], tmp_path_factory: pytest.TempPathFactory) -> Path:  # noqa: F811
    root = tmp_path_factory.mktemp("elite")
    video, keypoints = slowmo
    ingest(
        video,
        athlete="Test Sprinter",
        sex="M",
        start_type="blocks",
        capture_fps=CAPTURE,
        capture_fps_check="synthetic, written at 240 fps",
        root=root,
        keypoints=keypoints,
    )
    rejected = root / "x" / "x-bad"
    rejected.mkdir(parents=True)
    meta = ClipMetadata(
        clip_id="x-bad",
        athlete="X",
        sex="F",
        start_type="blocks",
        video="bad.mp4",
        playback_fps=30,
        time_scale=1,
        usage="rejected",
        analysed_at="2026-12-01",
    )
    (rejected / "meta.json").write_text(meta.model_dump_json())
    return root


def test_elite_library_is_served_for_the_comparison(settings: Settings, library_dir: Path) -> None:
    with make_client(settings.model_copy(update={"elite_dir": library_dir})) as client:
        clips = client.get("/api/elite").json()
        assert [c["clip_id"] for c in clips] == ["test-sprinter-slowmo"]  # rejected left out
        assert clips[0]["usage"] == "full"
        assert clips[0]["has_video"] is True  # browser copy made at ingestion
        assert clips[0]["time_scale"] == pytest.approx(PLAYBACK / CAPTURE)
        report = client.get("/api/elite/test-sprinter-slowmo/report").json()
        assert report["time_scale"] == pytest.approx(0.125)
        assert len(report["events"]["contacts"]) == 4
        track = client.get("/api/elite/test-sprinter-slowmo/keypoints").json()
        # keypoints stay on the video clock (the player's), unlike the report's real times
        assert track["t"][1] == pytest.approx(1 / PLAYBACK, abs=1e-4)
        video = client.get("/api/elite/test-sprinter-slowmo/video", headers={"Range": "bytes=0-99"})
        assert video.status_code == 206
        for bad in ("x-bad", "nope", "..%2F..%2Fetc", "Test_Sprinter"):
            assert client.get(f"/api/elite/{bad}/report").status_code == 404


def test_empty_library(settings: Settings, tmp_path: Path) -> None:
    with make_client(settings.model_copy(update={"elite_dir": tmp_path / "none"})) as client:
        assert client.get("/api/elite").json() == []


def test_elite_clips_are_never_served_when_the_library_is_off(
    settings: Settings, library_dir: Path
) -> None:
    """Public deployments (the Docker image) show aggregated elite statistics only."""
    off = settings.model_copy(update={"elite_dir": library_dir, "elite_library": False})
    with make_client(off) as client:
        assert client.get("/api/elite").status_code == 404
        assert client.get("/api/elite/test-sprinter-slowmo/keypoints").status_code == 404
        assert client.get("/api/elite/test-sprinter-slowmo/video").status_code == 404


def test_elite_library_switch_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SPRINTLAB_ELITE_LIBRARY", "0")
    assert Settings.from_env().elite_library is False
    monkeypatch.delenv("SPRINTLAB_ELITE_LIBRARY")
    assert Settings.from_env().elite_library is True
