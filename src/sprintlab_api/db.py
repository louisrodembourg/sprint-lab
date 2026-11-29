"""SQLite tables of the local app: training sessions and their clips (ADR 0009).

A clip's analysis state lives on the clip row itself (one job per clip):
``uploading → queued → running → done | failed``. ``verdict`` is the analysis outcome
(``ok`` / ``inconclusive``), distinct from a crash (``failed``, with ``error``).
"""

# No ``from __future__ import annotations``: SQLModel reads the annotations at class creation.

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Literal

from sqlalchemy import Engine, event
from sqlmodel import Field, SQLModel, create_engine

ClipStatus = Literal["uploading", "queued", "running", "done", "failed"]
TERMINAL: frozenset[str] = frozenset({"done", "failed"})


def now() -> datetime:
    return datetime.now(UTC)


class TrainingSession(SQLModel, table=True):
    __tablename__ = "training_session"

    id: int | None = Field(default=None, primary_key=True)
    day: date
    place: str = ""
    notes: str = ""
    created_at: datetime = Field(default_factory=now)


class Clip(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    session_id: int = Field(foreign_key="training_session.id", index=True)
    filename: str
    start_type: str = "blocks"
    status: str = "queued"
    step: str = ""
    verdict: str | None = None
    error: str | None = None
    created_at: datetime = Field(default_factory=now)
    finished_at: datetime | None = None


def make_engine(db_path: Path) -> Engine:
    """SQLite engine usable from the request threads and the worker thread."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_connection, _record):  # type: ignore[no-untyped-def]
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")  # readers (SSE) never block the worker
        cursor.close()

    SQLModel.metadata.create_all(engine)
    return engine
