"""SQLite tables of the local app: training sessions and their clips (ADR 0009).

A clip's analysis state lives on the clip row itself (one job per clip):
``uploading → queued → running → done | failed``. ``verdict`` is the analysis outcome
(``ok`` / ``inconclusive``), distinct from a crash (``failed``, with ``error``).
"""

# No ``from __future__ import annotations``: SQLModel reads the annotations at class creation.

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Literal

from sqlalchemy import DateTime, Dialect, Engine, TypeDecorator, delete, event, update
from sqlmodel import Field, Session, SQLModel, col, create_engine

ClipStatus = Literal["uploading", "queued", "running", "done", "failed"]
TERMINAL: frozenset[str] = frozenset({"done", "failed"})
#: A clip in these states may be deleted; ``uploading`` / ``running`` ones are being written.
IDLE: tuple[str, ...] = ("queued", "done", "failed")


def now() -> datetime:
    return datetime.now(UTC)


class UTCDateTime(TypeDecorator[datetime]):
    """SQLite stores naive datetimes: store UTC, give back aware UTC (``...Z`` in the JSON)."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        return None if value is None else value.astimezone(UTC).replace(tzinfo=None)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        return None if value is None else value.replace(tzinfo=UTC)


class TrainingSession(SQLModel, table=True):
    __tablename__ = "training_session"
    __table_args__: Any = {"sqlite_autoincrement": True}  # ids never reused (SSE, UI cache)

    id: int | None = Field(default=None, primary_key=True)
    day: date
    place: str = ""
    notes: str = ""
    created_at: datetime = Field(default_factory=now, sa_type=UTCDateTime)


class Clip(SQLModel, table=True):
    __table_args__: Any = {"sqlite_autoincrement": True}

    id: int | None = Field(default=None, primary_key=True)
    session_id: int = Field(foreign_key="training_session.id", index=True)
    filename: str
    start_type: str = "blocks"
    status: str = "queued"
    step: str = ""
    verdict: str | None = None
    error: str | None = None
    created_at: datetime = Field(default_factory=now, sa_type=UTCDateTime)
    finished_at: datetime | None = Field(default=None, sa_type=UTCDateTime)


def transition(db: Session, clip_id: int, source: tuple[str, ...], **values: object) -> bool:
    """Atomically update a clip only if its status is in ``source`` (no read-then-write race
    between the worker and a delete request); False if it is not (anymore) in that state."""
    stmt = update(Clip).where(col(Clip.id) == clip_id, col(Clip.status).in_(source)).values(values)
    return db.exec(stmt).rowcount == 1


def delete_if_idle(db: Session, clip_id: int) -> bool:
    """Atomically delete a clip row unless it is being uploaded or analysed."""
    stmt = delete(Clip).where(col(Clip.id) == clip_id, col(Clip.status).in_(IDLE))
    return db.exec(stmt).rowcount == 1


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
