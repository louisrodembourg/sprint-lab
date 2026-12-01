from fastapi.testclient import TestClient
from sqlmodel import Session

from sprintlab.metrics.core import MetricValue
from sprintlab.report.model import Report
from sprintlab_api.config import Settings
from sprintlab_api.db import Clip
from tests.api.helpers import new_session


def _report(value: float, verdict: str = "ok") -> Report:
    return Report(
        generated_at="2026-12-02T00:00:00+00:00",
        sprintlab_version="test",
        video="start.mov",
        verdict="ok" if verdict == "ok" else "inconclusive",
        start_type="three_point",
        metrics=[
            MetricValue(metric_id="contact_time_1", value=value, unit="s", confidence=0.8),
        ],
    )


def test_session_summary(client: TestClient, settings: Settings) -> None:
    sid = new_session(client)
    rows = [
        (0.20, "done", "ok"),
        (0.21, "done", "ok"),
        (0.19, "done", "ok"),
        (0.50, "done", "inconclusive"),
        (0.30, "running", None),
    ]
    with Session(client.app.state.engine) as db:  # type: ignore[attr-defined]
        for value, state, verdict in rows:
            clip = Clip(
                session_id=sid,
                filename="s.mov",
                start_type="three_point",
                status=state,
                verdict=verdict,
            )
            db.add(clip)
            db.commit()
            db.refresh(clip)
            assert clip.id is not None
            _report(value, verdict or "ok").save(settings.clip_dir(clip.id) / "report.json")
    with Session(client.app.state.engine) as db:  # type: ignore[attr-defined]
        broken = Clip(session_id=sid, filename="old.mov", status="done", verdict="ok")
        db.add(broken)
        db.commit()
        db.refresh(broken)
        assert broken.id is not None
    path = settings.clip_dir(broken.id) / "report.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('{"schema_version": 0}')  # an older, unreadable report is left out
    body = client.get(f"/api/sessions/{sid}/summary").json()
    (summary,) = body
    assert summary["start_type"] == "three_point"
    assert len(summary["starts"]) == 3  # the running clip is not included yet
    assert len(summary["left_out"]) == 1
    (metric,) = summary["metrics"]
    assert metric["metric_id"] == "contact_time_1"
    assert abs(metric["sd"] - 0.01) < 1e-9
    assert client.get(f"/api/sessions/{new_session(client)}/summary").json() == []
    assert client.get("/api/sessions/999/summary").status_code == 404
