from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sprintlab_api.app import create_app
from sprintlab_api.config import Settings
from tests.api.helpers import make_client, new_session, upload, worker


def test_synthetic_pose_model_gives_a_complete_analysis(settings: Settings, video: bytes) -> None:
    """The model of the end-to-end tests and the demo: no weights, a known block start."""
    synthetic = settings.model_copy(update={"pose_model": "synthetic"})
    with make_client(synthetic, None) as client:
        sid = new_session(client)
        ids = [upload(client, sid, video, start_type="blocks").json()["id"] for _ in range(2)]
        worker(client).join()
        for clip_id in ids:  # a fresh replay per clip: both get the same full analysis
            report = client.get(f"/api/clips/{clip_id}/report").json()
            assert report["verdict"] == "ok", report["reasons"]
            assert report["pose"]["model"].startswith("synthetic")
            assert len(report["events"]["contacts"]) == 4
            assert report["advice"]
            assert "synthetic_pose" in {r["code"] for r in report["reasons"]}
        track = client.get(f"/api/clips/{ids[0]}/keypoints").json()
        assert len(track["t"]) >= 120


@pytest.fixture
def dist(tmp_path: Path) -> Path:
    root = tmp_path / "dist"
    (root / "assets").mkdir(parents=True)
    (root / "index.html").write_text("<!doctype html><title>Sprint Lab</title>")
    (root / "assets" / "app.js").write_text("console.log(1)")
    (tmp_path / "secret.txt").write_text("outside")
    return root


def test_built_web_app_is_served_with_client_side_routes(settings: Settings, dist: Path) -> None:
    with TestClient(create_app(settings.model_copy(update={"web_dist": dist}))) as client:
        assert client.get("/assets/app.js").text == "console.log(1)"
        for route in ("/", "/sessions/3", "/compare?a=1&b=2", "/clips/7"):
            r = client.get(route)
            assert r.status_code == 200
            assert "<title>Sprint Lab</title>" in r.text
        assert client.get("/api/health").json() == {"status": "ok"}
        assert client.get("/api/nothing").status_code == 404
        assert client.get("/assets/index-old.js").status_code == 404
        assert "outside" not in client.get("/../secret.txt").text
        assert "outside" not in client.get("/%2e%2e/secret.txt").text


def test_missing_web_build_fails_at_startup(settings: Settings, tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="npm run build"):
        create_app(settings.model_copy(update={"web_dist": tmp_path / "nope"}))


def test_pose_model_and_web_dist_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SPRINTLAB_POSE_MODEL", "synthetic")
    monkeypatch.setenv("SPRINTLAB_WEB_DIST", "/srv/web")
    s = Settings.from_env()
    assert (s.pose_model, s.web_dist) == ("synthetic", Path("/srv/web"))
    monkeypatch.setenv("SPRINTLAB_POSE_MODEL", "yolo")
    with pytest.raises(ValueError, match="rtmpose or synthetic"):
        Settings.from_env()
