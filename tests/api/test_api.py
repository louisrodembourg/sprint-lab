import json
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from sprintlab_api.config import Settings
from sprintlab_api.db import Clip, TrainingSession, delete_if_idle, make_engine, transition
from sprintlab_api.worker import Worker
from tests.api.helpers import make_client, new_session, upload, worker
from tests.fakes import FakePoseModel

STATUSES = ("uploading", "queued", "running", "done", "failed")


def test_health_and_sessions(client: TestClient) -> None:
    assert client.get("/api/health").json() == {"status": "ok"}
    sid = new_session(client)
    client.post("/api/sessions", json={"day": "2026-12-01"})
    days = [s["day"] for s in client.get("/api/sessions").json()]
    assert days == ["2026-12-01", "2026-11-29"]  # most recent first
    one = client.get(f"/api/sessions/{sid}").json()
    assert one["place"] == "stade"
    assert one["clips"] == []
    assert client.get("/api/sessions/999").status_code == 404


def test_upload_is_analysed_by_the_worker(
    client: TestClient, settings: Settings, video: bytes
) -> None:
    sid = new_session(client)
    r = upload(client, sid, video, start_type="three_point")
    assert r.status_code == 201
    clip = r.json()
    assert clip["status"] in {"queued", "running", "done"}
    assert clip["start_type"] == "three_point"
    worker(client).join()
    done = client.get(f"/api/clips/{clip['id']}").json()
    assert done["status"] == "done", done["error"]
    assert done["verdict"] in {"ok", "inconclusive"}
    assert done["finished_at"] is not None
    report = client.get(f"/api/clips/{clip['id']}/report").json()
    assert report["start_type"] == "three_point"
    assert report["pose"]["model"] == "fake", report["reasons"]
    folder = settings.clip_dir(clip["id"])
    assert (folder / "source.mp4").read_bytes() == video
    assert (folder / "report.json").exists()
    assert not (folder / "annotated.mp4").exists()  # the web player draws the skeleton
    assert client.get(f"/api/sessions/{sid}").json()["clips"][0]["id"] == clip["id"]


def test_progress_stream_ends_with_the_final_status(client: TestClient, video: bytes) -> None:
    clip = upload(client, new_session(client), video).json()
    with client.stream("GET", f"/api/clips/{clip['id']}/progress") as stream:
        body = "".join(stream.iter_text())
    assert "event: status" in body
    last = body.strip().split("event: status")[-1]
    assert '"status":"done"' in last
    assert client.get("/api/clips/999/progress").status_code == 404


def _sse(client: TestClient, path: str) -> list[tuple[str, dict[str, object]]]:
    """The (event, data) pairs of a server-sent event stream, read to its end."""
    with client.stream("GET", path) as stream:
        body = "".join(stream.iter_text())
    events = []
    for block in body.replace("\r\n", "\n").strip().split("\n\n"):
        # Lines starting with ":" are comments: the keep-alive pings sse-starlette sends every
        # 15 s (browsers ignore them). A slow analysis (CI) makes the stream last that long.
        lines = [line for line in block.splitlines() if not line.startswith(":")]
        fields = dict(line.split(": ", 1) for line in lines if ": " in line)
        if fields:
            events.append((fields["event"], json.loads(fields["data"])))
    return events


def test_session_progress_streams_every_clip_until_none_is_active(
    client: TestClient, video: bytes
) -> None:
    sid = new_session(client)
    first = upload(client, sid, video).json()["id"]
    second = upload(client, sid, video).json()["id"]
    events = _sse(client, f"/api/sessions/{sid}/progress")
    assert events[-1] == ("end", {"id": sid})
    final = {d["id"]: d["status"] for e, d in events if e == "clip"}
    assert final == {first: "done", second: "done"}
    # Nothing active any more: the current states, then the end, at once.
    again = _sse(client, f"/api/sessions/{sid}/progress")
    assert [e for e, _ in again] == ["clip", "clip", "end"]
    assert client.get("/api/sessions/999/progress").status_code == 404


@pytest.mark.parametrize(
    ("name", "data", "code"),
    [
        ("notes.txt", b"hello", 415),
        ("start.mov", b"", 422),
        ("start.mov", b"x" * (5 * 2**20 + 1), 413),  # caught while copying
        ("start.mov", b"x" * (7 * 2**20), 413),  # caught from Content-Length, before parsing
    ],
)
def test_bad_uploads_are_refused_and_leave_nothing(
    client: TestClient, settings: Settings, name: str, data: bytes, code: int
) -> None:
    sid = new_session(client)
    assert upload(client, sid, data, name=name).status_code == code
    assert client.get(f"/api/sessions/{sid}").json()["clips"] == []
    clips = settings.data_dir / "clips"
    assert not clips.exists() or not any(clips.iterdir())


def test_upload_to_a_missing_session_or_with_a_bad_start_type(
    client: TestClient, video: bytes
) -> None:
    assert upload(client, 999, video).status_code == 404
    assert upload(client, new_session(client), video, start_type="crouch").status_code == 422


def test_a_crash_is_reported_not_swallowed(settings: Settings, video: bytes) -> None:
    def broken() -> FakePoseModel:
        raise RuntimeError("weights download failed")

    with make_client(settings, broken) as client:
        clip = upload(client, new_session(client), video).json()
        worker(client).join()
        failed = client.get(f"/api/clips/{clip['id']}").json()
        assert failed["status"] == "failed"
        assert failed["error"] == "RuntimeError: weights download failed"
        assert client.get(f"/api/clips/{clip['id']}/report").status_code == 404


def test_restart_fails_interrupted_clips_and_resumes_queued_ones(
    settings: Settings, video: bytes
) -> None:
    engine = make_engine(settings.db_path)
    with Session(engine) as db:
        session = TrainingSession(day=date(2026, 11, 29))
        db.add(session)
        db.commit()
        assert session.id is not None
        running = Clip(session_id=session.id, filename="a.mp4", status="running")
        queued = Clip(session_id=session.id, filename="b.mp4", status="queued")
        half = Clip(session_id=session.id, filename="c.mp4", status="uploading")
        db.add_all([running, queued, half])
        db.commit()
        ids = running.id, queued.id
        assert half.id is not None
        half_id = half.id
    settings.clip_dir(half_id).mkdir(parents=True)
    engine.dispose()
    assert ids[1] is not None
    folder = settings.clip_dir(ids[1])
    folder.mkdir(parents=True)
    (folder / "source.mp4").write_bytes(video)
    with make_client(settings) as client:
        worker(client).join()
        a, b = (client.get(f"/api/clips/{i}").json() for i in ids)
        assert client.get(f"/api/clips/{half_id}").status_code == 404
    assert a["status"] == "failed"
    assert "interrupted" in a["error"]
    assert b["status"] == "done"
    assert not settings.clip_dir(half_id).exists()  # half upload removed


def test_delete_clip_and_session(client: TestClient, settings: Settings, video: bytes) -> None:
    sid = new_session(client)
    first = upload(client, sid, video).json()["id"]
    second = upload(client, sid, video).json()["id"]
    worker(client).join()
    assert client.delete(f"/api/clips/{first}").status_code == 204
    assert not settings.clip_dir(first).exists()
    assert client.get(f"/api/clips/{first}").status_code == 404
    with Session(client.app.state.engine) as db:  # type: ignore[attr-defined]
        clip = db.get(Clip, second)
        assert clip is not None
        clip.status = "running"
        db.add(clip)
        db.commit()
    assert client.delete(f"/api/clips/{second}").status_code == 409
    assert client.delete(f"/api/sessions/{sid}").status_code == 409
    with Session(client.app.state.engine) as db:  # type: ignore[attr-defined]
        clip = db.get(Clip, second)
        assert clip is not None
        clip.status = "done"
        db.add(clip)
        db.commit()
    assert client.delete(f"/api/sessions/{sid}").status_code == 204
    assert not settings.clip_dir(second).exists()
    assert client.get(f"/api/sessions/{sid}").status_code == 404


def test_status_changes_are_atomic(settings: Settings) -> None:
    """The worker claims a clip and a delete removes one in single conditional statements."""
    engine = make_engine(settings.db_path)
    with Session(engine) as db:
        session = TrainingSession(day=date(2026, 11, 29))
        db.add(session)
        db.commit()
        assert session.id is not None
        clips = [Clip(session_id=session.id, filename=f"{s}.mp4", status=s) for s in STATUSES]
        db.add_all(clips)
        db.commit()
        ids = {c.status: c.id or 0 for c in clips}
        assert transition(db, ids["queued"], ("queued",), status="running")
        assert not transition(db, ids["queued"], ("queued",), status="running")  # claimed once
        deletable = {s for s in STATUSES if delete_if_idle(db, ids[s])}
        db.commit()
    assert deletable == {"done", "failed"}  # "queued" was claimed above, now running
    Worker(engine, settings, FakePoseModel)._process(ids["done"])  # deleted: no-op, no crash
    engine.dispose()


def test_ids_are_never_reused_and_times_are_utc(client: TestClient, video: bytes) -> None:
    sid = new_session(client)
    first = upload(client, sid, video).json()
    worker(client).join()
    assert client.delete(f"/api/clips/{first['id']}").status_code == 204
    second = upload(client, sid, video).json()
    worker(client).join()
    assert second["id"] > first["id"]
    finished = client.get(f"/api/clips/{second['id']}").json()["finished_at"]
    assert datetime.fromisoformat(finished).utcoffset() == timedelta(0)
    created = client.get(f"/api/sessions/{sid}").json()["created_at"]
    assert datetime.fromisoformat(created).tzinfo is not None


def test_serve_command_starts_uvicorn(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import uvicorn
    from typer.testing import CliRunner

    from sprintlab.cli import app

    calls: list[dict[str, object]] = []
    monkeypatch.setattr(uvicorn, "run", lambda application, **kw: calls.append(kw))
    monkeypatch.setenv("SPRINTLAB_APP_DATA", str(tmp_path))
    result = CliRunner().invoke(app, ["serve", "--port", "8123"])
    assert result.exit_code == 0, result.output
    assert calls == [{"host": "127.0.0.1", "port": 8123}]


def test_settings_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SPRINTLAB_POSE_SIZE", "x")
    monkeypatch.setenv("SPRINTLAB_MAX_UPLOAD_MB", "10")
    s = Settings.from_env()
    assert (s.pose_size, s.max_upload_mb) == ("x", 10)
    monkeypatch.setenv("SPRINTLAB_POSE_SIZE", "l")
    with pytest.raises(ValueError, match="m or x"):
        Settings.from_env()
