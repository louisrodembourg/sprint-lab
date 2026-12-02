"""HTTP routes: training sessions, clip upload, analysis progress (SSE) and reports."""

from __future__ import annotations

import json
import shutil
from collections.abc import AsyncIterator, Iterator
from typing import Annotated

import anyio
from fastapi import APIRouter, Depends, Form, HTTPException, Request, UploadFile, status
from sqlalchemy import Engine
from sqlmodel import Session, col, select
from sse_starlette import EventSourceResponse, ServerSentEvent

from sprintlab.geometry.calibration import CalibrationInput, from_cones
from sprintlab.report.model import Report
from sprintlab.session import Start, StartTypeSummary, summarise
from sprintlab_api.config import VIDEO_EXTENSIONS, Settings
from sprintlab_api.db import TERMINAL, Clip, TrainingSession, delete_if_idle, transition
from sprintlab_api.schemas import (
    CalibrationResult,
    ClipRead,
    SessionCreate,
    SessionRead,
    StartTypeIn,
)
from sprintlab_api.worker import Worker

router = APIRouter(prefix="/api")
_CHUNK = 1 << 20
#: How often the progress stream checks the clip state (the worker writes it to SQLite).
POLL_S = 0.5


def _engine(request: Request) -> Engine:
    engine: Engine = request.app.state.engine
    return engine


def _settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def _worker(request: Request) -> Worker:
    worker: Worker = request.app.state.worker
    return worker


def _session(engine: Annotated[Engine, Depends(_engine)]) -> Iterator[Session]:
    with Session(engine) as db:
        yield db


Db = Annotated[Session, Depends(_session)]
Config = Annotated[Settings, Depends(_settings)]


def _get_session(db: Session, session_id: int) -> TrainingSession:
    session = db.get(TrainingSession, session_id)
    if session is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"session {session_id} not found")
    return session


def _get_clip(db: Session, clip_id: int) -> Clip:
    clip = db.get(Clip, clip_id)
    if clip is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"clip {clip_id} not found")
    return clip


def _clips_of(db: Session, session_id: int) -> list[Clip]:
    query = select(Clip).where(Clip.session_id == session_id).order_by(col(Clip.id))
    return list(db.exec(query))


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.post("/sessions", status_code=status.HTTP_201_CREATED)
def create_session(body: SessionCreate, db: Db) -> SessionRead:
    session = TrainingSession(day=body.day, place=body.place, notes=body.notes)
    db.add(session)
    db.commit()
    db.refresh(session)
    return SessionRead.of(session, [])


@router.get("/sessions")
def list_sessions(db: Db) -> list[SessionRead]:
    sessions = db.exec(
        select(TrainingSession).order_by(col(TrainingSession.day).desc(), col(TrainingSession.id))
    )
    return [SessionRead.of(s, _clips_of(db, s.id or 0)) for s in sessions]


@router.get("/sessions/{session_id}")
def get_session(session_id: int, db: Db) -> SessionRead:
    session = _get_session(db, session_id)
    return SessionRead.of(session, _clips_of(db, session_id))


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_session(session_id: int, db: Db, settings: Config) -> None:
    session = _get_session(db, session_id)
    ids = [c.id for c in _clips_of(db, session_id) if c.id is not None]
    for clip_id in ids:
        if not delete_if_idle(db, clip_id):
            db.rollback()
            raise HTTPException(
                status.HTTP_409_CONFLICT, "a clip of this session is being uploaded or analysed"
            )
    db.delete(session)
    db.commit()
    for clip_id in ids:
        shutil.rmtree(settings.clip_dir(clip_id), ignore_errors=True)
    shutil.rmtree(settings.calibration_file(session_id).parent, ignore_errors=True)


@router.post("/sessions/{session_id}/clips", status_code=status.HTTP_201_CREATED)
def upload_clip(
    session_id: int,
    file: UploadFile,
    db: Db,
    settings: Config,
    worker: Annotated[Worker, Depends(_worker)],
    start_type: Annotated[StartTypeIn, Form()] = "blocks",
) -> ClipRead:
    """Store the video and queue its analysis."""
    _get_session(db, session_id)
    name = file.filename or "video"
    suffix = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if suffix not in VIDEO_EXTENSIONS:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            f"expected a video ({', '.join(sorted(VIDEO_EXTENSIONS))}), got {name!r}",
        )
    clip = Clip(session_id=session_id, filename=name, start_type=start_type, status="uploading")
    db.add(clip)
    db.commit()
    db.refresh(clip)
    assert clip.id is not None
    folder = settings.clip_dir(clip.id)
    folder.mkdir(parents=True, exist_ok=True)
    limit, size = settings.max_upload_mb << 20, 0
    try:
        with (folder / f"source{suffix}").open("wb") as out:
            while chunk := file.file.read(_CHUNK):
                size += len(chunk)
                if size > limit:
                    raise HTTPException(
                        status.HTTP_413_CONTENT_TOO_LARGE,
                        f"video larger than {settings.max_upload_mb} MB",
                    )
                out.write(chunk)
        if size == 0:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "empty file")
    except BaseException:  # refused, disk full, client gone: leave nothing behind, then re-raise
        _remove_clip(db, settings, clip)
        db.commit()
        raise
    transition(db, clip.id, ("uploading",), status="queued")
    db.commit()
    db.refresh(clip)
    worker.submit(clip.id)
    return ClipRead.of(clip)


@router.get("/clips/{clip_id}")
def get_clip(clip_id: int, db: Db) -> ClipRead:
    return ClipRead.of(_get_clip(db, clip_id))


def _remove_clip(db: Session, settings: Settings, clip: Clip) -> None:
    if clip.id is not None:
        shutil.rmtree(settings.clip_dir(clip.id), ignore_errors=True)
    db.delete(clip)


@router.delete("/clips/{clip_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_clip(clip_id: int, db: Db, settings: Config) -> None:
    _get_clip(db, clip_id)
    if not delete_if_idle(db, clip_id):
        raise HTTPException(status.HTTP_409_CONFLICT, "the clip is being uploaded or analysed")
    db.commit()
    shutil.rmtree(settings.clip_dir(clip_id), ignore_errors=True)


@router.get("/clips/{clip_id}/report")
def get_report(clip_id: int, db: Db, settings: Config) -> Report:
    clip = _get_clip(db, clip_id)
    path = settings.clip_dir(clip_id) / "report.json"
    if clip.status != "done" or not path.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"clip {clip_id} has no report yet")
    return Report.load(path)


@router.get("/sessions/{session_id}/calibration")
def get_calibration(session_id: int, db: Db, settings: Config) -> CalibrationInput | None:
    """The cones clicked for this session, or null when it is not calibrated."""
    _get_session(db, session_id)
    path = settings.calibration_file(session_id)
    if not path.exists():
        return None
    try:
        return CalibrationInput.model_validate_json(path.read_text("utf-8"))
    except ValueError:
        return None


def _reanalyse(db: Session, worker: Worker, session_id: int) -> list[int]:
    """Queue the finished clips of the session again (keypoints reused): new calibration."""
    queued = []
    for clip in _clips_of(db, session_id):
        if clip.id is not None and transition(
            db, clip.id, ("done", "failed"), status="queued", step="", verdict=None, error=None,
            finished_at=None,
        ):  # fmt: skip
            queued.append(clip.id)
    db.commit()
    for clip_id in queued:
        worker.submit(clip_id)
    return queued


@router.put("/sessions/{session_id}/calibration")
def put_calibration(
    session_id: int,
    body: CalibrationInput,
    db: Db,
    settings: Config,
    worker: Annotated[Worker, Depends(_worker)],
) -> CalibrationResult:
    """Save the clicked cones and re-analyse the session's clips with distances in metres."""
    _get_session(db, session_id)
    try:
        scale = from_cones(body)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    path = settings.calibration_file(session_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return CalibrationResult(scale=scale, reanalysed=_reanalyse(db, worker, session_id))


@router.delete("/sessions/{session_id}/calibration", status_code=status.HTTP_204_NO_CONTENT)
def delete_calibration(
    session_id: int, db: Db, settings: Config, worker: Annotated[Worker, Depends(_worker)]
) -> None:
    """Forget the cones (distances fall back to the athlete profile or ratios) and re-analyse."""
    _get_session(db, session_id)
    path = settings.calibration_file(session_id)
    if path.exists():
        path.unlink()
        _reanalyse(db, worker, session_id)


@router.get("/sessions/{session_id}/summary")
def session_summary(session_id: int, db: Db, settings: Config) -> list[StartTypeSummary]:
    """The athlete's own variability over the analysed starts of the session, per start type.

    Starts are labelled by clip id, in upload order; unfinished clips are not included yet.
    """
    _get_session(db, session_id)
    starts = []
    for clip in _clips_of(db, session_id):
        if clip.id is None or clip.status != "done":
            continue
        path = settings.clip_dir(clip.id) / "report.json"
        try:
            starts.append(Start(str(clip.id), Report.load(path)))
        except (OSError, ValueError):  # missing or from an older schema: leave it out
            continue
    return summarise(starts)


@router.get("/clips/{clip_id}/progress", response_class=EventSourceResponse)
async def clip_progress(clip_id: int, request: Request) -> EventSourceResponse:
    """Server-sent ``status`` events (a ``ClipRead``) on every change, until the clip finishes."""
    engine = _engine(request)

    def read() -> ClipRead | None:
        with Session(engine) as db:
            clip = db.get(Clip, clip_id)
            return None if clip is None else ClipRead.of(clip)

    if await anyio.to_thread.run_sync(read) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"clip {clip_id} not found")

    async def events() -> AsyncIterator[ServerSentEvent]:
        last = None
        while True:
            clip = await anyio.to_thread.run_sync(read)
            if clip is None:
                yield ServerSentEvent(data=json.dumps({"id": clip_id}), event="deleted")
                return
            data = clip.model_dump_json()
            if data != last:
                yield ServerSentEvent(data=data, event="status")
                last = data
            if clip.status in TERMINAL:
                return
            await anyio.sleep(POLL_S)

    return EventSourceResponse(events())


@router.get("/sessions/{session_id}/progress", response_class=EventSourceResponse)
async def session_progress(session_id: int, request: Request) -> EventSourceResponse:
    """One stream for a whole session (a browser allows ~6 connections per server, so not one per
    clip): a ``clip`` event (a ``ClipRead``) whenever a clip changes, ``removed`` when one is
    deleted, then ``end`` once no clip is uploading, queued or running (``deleted`` if the session
    itself is removed). The client must close on ``end``, or EventSource reconnects."""
    engine = _engine(request)

    def read() -> list[ClipRead] | None:
        with Session(engine) as db:
            if db.get(TrainingSession, session_id) is None:
                return None
            return [ClipRead.of(c) for c in _clips_of(db, session_id)]

    if await anyio.to_thread.run_sync(read) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"session {session_id} not found")

    async def events() -> AsyncIterator[ServerSentEvent]:
        last: dict[int, str] = {}
        while True:
            clips = await anyio.to_thread.run_sync(read)
            if clips is None:
                yield ServerSentEvent(data=json.dumps({"id": session_id}), event="deleted")
                return
            now = {c.id: c.model_dump_json() for c in clips}
            for clip_id in last.keys() - now.keys():
                yield ServerSentEvent(data=json.dumps({"id": clip_id}), event="removed")
            for clip_id, data in now.items():
                if last.get(clip_id) != data:
                    yield ServerSentEvent(data=data, event="clip")
            last = now
            if all(c.status in TERMINAL for c in clips):
                yield ServerSentEvent(data=json.dumps({"id": session_id}), event="end")
                return
            await anyio.sleep(POLL_S)

    return EventSourceResponse(events())
