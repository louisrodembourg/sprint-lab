"""Helpers of the API tests."""

from fastapi.testclient import TestClient

from sprintlab_api.app import create_app
from sprintlab_api.config import Settings
from sprintlab_api.worker import Worker
from tests.fakes import FakePoseModel


def make_client(settings: Settings, factory=FakePoseModel) -> TestClient:  # type: ignore[no-untyped-def]
    return TestClient(create_app(settings, model_factory=factory))


def worker(client: TestClient) -> Worker:
    w: Worker = client.app.state.worker  # type: ignore[attr-defined]
    return w


def new_session(client: TestClient) -> int:
    r = client.post("/api/sessions", json={"day": "2026-11-29", "place": "stade"})
    assert r.status_code == 201
    sid: int = r.json()["id"]
    return sid


def upload(client: TestClient, sid: int, data: bytes, name: str = "start.mp4", **form: str):  # type: ignore[no-untyped-def]
    return client.post(
        f"/api/sessions/{sid}/clips", files={"file": (name, data, "video/mp4")}, data=form
    )
