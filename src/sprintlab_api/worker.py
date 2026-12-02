"""One background thread running the analyses, first in, first out (ADR 0009).

Pose estimation takes about a minute per clip on a laptop CPU and uses every core: one worker is
enough for a single-user local app and keeps the pose model loaded between clips.
"""

from __future__ import annotations

import logging
import queue
import shutil
import threading
from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import Engine
from sqlmodel import Session, col, select

from sprintlab.analyze import analyze
from sprintlab.geometry.calibration import CalibrationInput
from sprintlab.io.athlete import AthleteProfile, load_athlete
from sprintlab.io.video import VideoReadError
from sprintlab.norms import StartType
from sprintlab.pose.base import PoseModel
from sprintlab.render import make_proxy
from sprintlab_api.config import Settings, source_video
from sprintlab_api.db import Clip, transition
from sprintlab_api.media import PROXY

log = logging.getLogger(__name__)

ModelFactory = Callable[[], PoseModel]


class Worker:
    def __init__(
        self, engine: Engine, settings: Settings, model_factory: ModelFactory | None = None
    ) -> None:
        self._engine = engine
        self._settings = settings
        self._factory = model_factory
        self._model: PoseModel | None = None
        self._queue: queue.Queue[int | None] = queue.Queue()
        self._thread = threading.Thread(target=self._run, name="sprintlab-worker", daemon=True)

    def start(self) -> None:
        """Recover from a previous shutdown (interrupted analyses failed, half uploads removed),
        re-queue waiting clips, start."""
        with Session(self._engine) as db:
            for clip in db.exec(select(Clip).where(Clip.status == "running")):
                clip.status = "failed"
                clip.error = "interrupted: the server stopped during analysis"
                clip.finished_at = datetime.now(UTC)
                db.add(clip)
            for clip in db.exec(select(Clip).where(Clip.status == "uploading")):
                # The upload never completed: nothing usable to analyse.
                if clip.id is not None:
                    shutil.rmtree(self._settings.clip_dir(clip.id), ignore_errors=True)
                db.delete(clip)
            db.commit()
            waiting = db.exec(
                select(Clip.id).where(Clip.status == "queued").order_by(col(Clip.id))
            ).all()
        for clip_id in waiting:
            if clip_id is not None:
                self._queue.put(clip_id)
        self._thread.start()

    def submit(self, clip_id: int) -> None:
        self._queue.put(clip_id)

    def stop(self, timeout: float = 5.0) -> None:
        self._queue.put(None)
        self._thread.join(timeout)

    def join(self) -> None:
        """Block until every submitted clip is processed (tests)."""
        self._queue.join()

    def _run(self) -> None:
        while True:
            clip_id = self._queue.get()
            try:
                if clip_id is None:
                    return
                self._process(clip_id)
            finally:
                self._queue.task_done()

    def _update(self, clip_id: int, **fields: object) -> None:
        with Session(self._engine) as db:
            clip = db.get(Clip, clip_id)
            if clip is None:  # deleted meanwhile
                return
            for key, value in fields.items():
                setattr(clip, key, value)
            db.add(clip)
            db.commit()

    def _pose_model(self) -> PoseModel:
        if self._factory is None and self._settings.pose_model == "synthetic":
            from sprintlab.pose.synthetic import SyntheticPoseModel

            return SyntheticPoseModel()  # counts frames: a new one per clip
        if self._model is None:
            if self._factory is not None:
                self._model = self._factory()
            else:
                from sprintlab.pose.rtmpose import RTMPoseHalpe26

                self._model = RTMPoseHalpe26(size=self._settings.pose_size)
        return self._model

    def _inputs(self, session_id: int) -> tuple[CalibrationInput | None, AthleteProfile | None]:
        """The session's clicked cones and the athlete profile; an unreadable file is ignored."""
        calibration = athlete = None
        path = self._settings.calibration_file(session_id)
        if path.exists():
            try:
                calibration = CalibrationInput.model_validate_json(path.read_text("utf-8"))
            except (OSError, ValueError):
                log.exception("calibration of session %s ignored", session_id)
        profile = self._settings.athlete_file
        if profile is not None and profile.exists():
            try:
                athlete = load_athlete(profile)
            except (OSError, ValueError):
                log.exception("athlete profile %s ignored", profile)
        return calibration, athlete

    def _cones_text(self, session_id: int) -> str | None:
        path = self._settings.calibration_file(session_id)
        try:
            return path.read_text("utf-8")
        except OSError:
            return None

    def _process(self, clip_id: int) -> None:
        with Session(self._engine) as db:
            clip = db.get(Clip, clip_id)
            if clip is None:
                return
            start_type: StartType = "three_point" if clip.start_type == "three_point" else "blocks"
            session_id = clip.session_id
            # Claim atomically: a delete request may have removed the clip since it was read.
            claimed = transition(db, clip_id, ("queued",), status="running", step="starting")
            db.commit()
        if not claimed:
            return
        folder = self._settings.clip_dir(clip_id)
        video = source_video(folder)
        if video is None:
            self._update(
                clip_id,
                status="failed",
                error="uploaded video not found on disk",
                finished_at=datetime.now(UTC),
            )
            return
        calibration, athlete = self._inputs(session_id)
        cones_before = self._cones_text(session_id)
        self._update(clip_id, step="browser video")
        try:
            if not (folder / PROXY).exists():  # re-analysis after a new calibration: keep it
                make_proxy(video, folder / PROXY)
        except VideoReadError as exc:  # the analysis below reports the unreadable video
            log.warning("no browser video for clip %s: %s", clip_id, exc)
        except Exception:  # the player needs it, the analysis does not: never stop the queue here
            log.exception("browser video of clip %s failed", clip_id)
        try:
            report = analyze(
                video,
                folder,
                model=self._pose_model(),
                start_type=start_type,
                keypoints=folder / "keypoints.parquet",  # re-analysis: no new pose estimation
                calibration=calibration,
                athlete=athlete,
                render=False,  # the web player draws the skeleton itself
                progress=lambda step: self._update(clip_id, step=step),
            )
        # Worker boundary: any crash must reach the user and must not kill the thread.
        except Exception as exc:
            log.exception("analysis of clip %s failed", clip_id)
            self._update(
                clip_id,
                status="failed",
                error=f"{type(exc).__name__}: {exc}",
                finished_at=datetime.now(UTC),
            )
        else:
            if self._cones_text(session_id) != cones_before:
                # The cones changed while this clip was analysed: run it again with the new ones.
                self._update(clip_id, status="queued", step="")
                self.submit(clip_id)
                return
            self._update(
                clip_id,
                status="done",
                step="",
                verdict=report.verdict,
                finished_at=datetime.now(UTC),
            )
