"""Shared fixtures of the API tests: an app on a temporary data folder with the fake pose model."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sprintlab_api.config import Settings
from tests.api.helpers import make_client
from tests.synthetic_video import checkerboard, constant, write_video


@pytest.fixture(scope="module")
def video(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    path = tmp_path_factory.mktemp("v") / "start.mp4"
    write_video(path, constant(60, 150), frame=checkerboard(720, 1280, 16))  # QC needs >= 2 s
    return path.read_bytes()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path / "app", max_upload_mb=5)


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with make_client(settings) as c:
        yield c
