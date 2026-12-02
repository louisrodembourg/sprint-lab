"""App settings (environment variables ``SPRINTLAB_*``) and on-disk layout of the app data."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

#: Containers a phone produces; anything else is refused at upload.
VIDEO_EXTENSIONS = frozenset({".mp4", ".mov", ".m4v"})


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True)

    #: Videos, analysis outputs and the SQLite database. Personal data: gitignored (``data/``).
    data_dir: Path = Path("data/app")
    max_upload_mb: int = 1024
    pose_size: Literal["m", "x"] = "m"
    #: ``synthetic`` replays the synthetic start instead of detecting (demo, end-to-end tests).
    pose_model: Literal["rtmpose", "synthetic"] = "rtmpose"
    #: Built web app (``web/dist``) served at ``/`` when set (Docker); otherwise run Vite.
    web_dist: Path | None = None
    #: Local elite library (``sprintlab ingest-elite``), shown in the comparison page.
    elite_dir: Path = Path("data/elite")
    #: Serve per-athlete elite clips (videos, keypoints): local personal use only, never in a
    #: public deployment (CLAUDE.md: aggregated elite statistics only). Off in the Docker image.
    elite_library: bool = True
    #: Athlete profile (sex for the CM model, taped thigh + shank as a fallback scale);
    #: ``data/athlete.yaml`` when run from the environment (``SPRINTLAB_ATHLETE``).
    athlete_file: Path | None = None

    @classmethod
    def from_env(cls) -> Settings:
        size = os.environ.get("SPRINTLAB_POSE_SIZE", "m")
        if size not in ("m", "x"):
            raise ValueError(f"SPRINTLAB_POSE_SIZE must be m or x, not {size!r}")
        model = os.environ.get("SPRINTLAB_POSE_MODEL", "rtmpose")
        if model not in ("rtmpose", "synthetic"):
            raise ValueError(f"SPRINTLAB_POSE_MODEL must be rtmpose or synthetic, not {model!r}")
        dist = os.environ.get("SPRINTLAB_WEB_DIST")
        return cls(
            data_dir=Path(os.environ.get("SPRINTLAB_APP_DATA", "data/app")),
            max_upload_mb=int(os.environ.get("SPRINTLAB_MAX_UPLOAD_MB", "1024")),
            pose_size="m" if size == "m" else "x",
            pose_model="synthetic" if model == "synthetic" else "rtmpose",
            web_dist=Path(dist) if dist else None,
            elite_dir=Path(os.environ.get("SPRINTLAB_ELITE_DIR", "data/elite")),
            elite_library=os.environ.get("SPRINTLAB_ELITE_LIBRARY", "1") == "1",
            athlete_file=Path(os.environ.get("SPRINTLAB_ATHLETE", "data/athlete.yaml")),
        )

    @property
    def db_path(self) -> Path:
        return self.data_dir / "sprintlab.db"

    def calibration_file(self, session_id: int) -> Path:
        """Cones clicked for one session (fixed camera: one calibration for all its clips)."""
        return self.data_dir / "sessions" / str(session_id) / "calibration.json"

    def clip_dir(self, clip_id: int) -> Path:
        """Folder of one clip: ``source.<ext>`` and the ``sprintlab.analyze`` outputs."""
        return self.data_dir / "clips" / str(clip_id)


def source_video(folder: Path) -> Path | None:
    """The uploaded video of a clip folder, whatever its extension."""
    return next((p for p in sorted(folder.glob("source.*")) if p.is_file()), None)
