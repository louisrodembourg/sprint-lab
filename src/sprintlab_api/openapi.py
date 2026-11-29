"""The OpenAPI schema, committed in ``docs/api/openapi.json`` (the web client types are generated
from it; a test fails when it is stale: run ``sprintlab openapi``)."""

from __future__ import annotations

import json
from pathlib import Path

from sprintlab_api.app import create_app

#: Committed location, relative to the repository root (the freshness test runs from there).
OPENAPI_PATH = Path("docs/api/openapi.json")


def openapi_json() -> str:
    schema = create_app().openapi()
    return json.dumps(schema, indent=2, ensure_ascii=False, sort_keys=True) + "\n"


def write_openapi(path: Path = OPENAPI_PATH) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(openapi_json(), encoding="utf-8")
    return path
