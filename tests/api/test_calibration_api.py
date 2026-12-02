from pathlib import Path

from sprintlab_api.config import Settings
from tests.api.helpers import make_client, new_session, upload, worker

CONES = {
    "cones": [{"x": 100, "y": 430, "distance_m": 0}, {"x": 433.3, "y": 430, "distance_m": 2}],
    "camera_to_cones_m": 8.0,
}


def test_calibration_reanalyses_the_session_with_metres(settings: Settings, video: bytes) -> None:
    synthetic = settings.model_copy(update={"pose_model": "synthetic"})
    with make_client(synthetic, None) as client:
        sid = new_session(client)
        clip_id = upload(client, sid, video, start_type="three_point").json()["id"]
        worker(client).join()
        before = client.get(f"/api/clips/{clip_id}/report").json()
        assert before["scale"] is None
        steps = {m["metric_id"]: m for m in before["metrics"]}
        assert steps["step_length_2"]["value"] is None  # metres need a scale
        assert steps["step_length_2_ratio"]["value"] is not None
        keypoints = settings.clip_dir(clip_id) / "keypoints.parquet"
        stamp = keypoints.stat().st_mtime_ns
        assert client.get(f"/api/sessions/{sid}/calibration").json() is None

        r = client.put(f"/api/sessions/{sid}/calibration", json=CONES)
        assert r.status_code == 200, r.text
        assert r.json()["reanalysed"] == [clip_id]
        assert r.json()["scale"]["method"] == "cones"
        worker(client).join()
        after = client.get(f"/api/clips/{clip_id}/report").json()
        assert after["verdict"] == "ok", after["reasons"]
        assert after["scale"]["method"] == "cones"
        steps = {m["metric_id"]: m for m in after["metrics"]}
        assert steps["step_length_2"]["value"] > 0
        assert keypoints.stat().st_mtime_ns == stamp  # pose not run again
        saved = client.get(f"/api/sessions/{sid}/calibration").json()
        assert saved["cones"][1]["distance_m"] == 2

        assert client.delete(f"/api/sessions/{sid}/calibration").status_code == 204
        worker(client).join()
        assert client.get(f"/api/clips/{clip_id}/report").json()["scale"] is None
        assert client.get(f"/api/sessions/{sid}/calibration").json() is None

        client.put(f"/api/sessions/{sid}/calibration", json=CONES)
        worker(client).join()
        assert client.delete(f"/api/sessions/{sid}").status_code == 204
        assert not Path(settings.calibration_file(sid)).exists()


def test_unusable_cones_are_refused(client, settings: Settings) -> None:  # type: ignore[no-untyped-def]
    sid = new_session(client)
    same = {"cones": [{"x": 1, "y": 1, "distance_m": 2}, {"x": 9, "y": 1, "distance_m": 2}]}
    r = client.put(f"/api/sessions/{sid}/calibration", json=same)
    assert r.status_code == 422
    assert "different distances" in r.text
    assert not settings.calibration_file(sid).exists()
    one = {"cones": [{"x": 1, "y": 1, "distance_m": 2}]}
    assert client.put(f"/api/sessions/{sid}/calibration", json=one).status_code == 422
    assert client.put("/api/sessions/999/calibration", json=CONES).status_code == 404
