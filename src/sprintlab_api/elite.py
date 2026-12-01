"""The local elite library in the web app: listed and served for the comparison page (ADR 0012).

Only on this machine: the clips are the user's own downloads, never published.
"""

from __future__ import annotations

import re
from pathlib import Path

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import FileResponse
from pydantic import BaseModel

from sprintlab.elite import PROXY, ClipMetadata, Usage, library, slugify
from sprintlab.io.video import VideoReadError
from sprintlab.norms import StartType
from sprintlab.report.model import Reason, Report
from sprintlab_api.media import Config, _track
from sprintlab_api.schemas import PoseTrack

router = APIRouter(prefix="/api/elite")
_CLIP_ID = re.compile(r"^[a-z0-9-]+$")


class EliteClipRead(BaseModel):
    clip_id: str
    athlete: str
    sex: str
    start_type: StartType
    usage: Usage
    usage_reasons: list[Reason]
    capture_fps: float | None
    time_scale: float
    #: the browser copy exists (ingestion makes it, best effort)
    has_video: bool = False

    @classmethod
    def of(cls, meta: ClipMetadata, root: Path) -> EliteClipRead:
        read = cls.model_validate(meta, from_attributes=True)
        proxy = root / slugify(meta.athlete) / meta.clip_id / PROXY
        return read.model_copy(update={"has_video": proxy.is_file()})


def _folder(root: Path, clip_id: str) -> Path:
    if not _CLIP_ID.match(clip_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown elite clip")
    for meta in library(root):
        if meta.clip_id == clip_id and meta.usage != "rejected":
            return root / slugify(meta.athlete) / clip_id
    raise HTTPException(status.HTTP_404_NOT_FOUND, f"elite clip {clip_id} not found")


def _file(root: Path, clip_id: str, name: str) -> Path:
    path = _folder(root, clip_id) / name
    if not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"elite clip {clip_id} has no {name}")
    return path


@router.get("")
def elite_clips(settings: Config) -> list[EliteClipRead]:
    """Usable clips of the local library (rejected ones are left out)."""
    root = settings.elite_dir
    return [EliteClipRead.of(m, root) for m in library(root) if m.usage != "rejected"]


@router.get("/{clip_id}/report")
def elite_report(clip_id: str, settings: Config) -> Report:
    return Report.load(_file(settings.elite_dir, clip_id, "report.json"))


@router.get("/{clip_id}/keypoints")
def elite_keypoints(clip_id: str, settings: Config) -> PoseTrack:
    """Keypoints on the video's own clock (the player's); the report's times are real times."""
    path = _file(settings.elite_dir, clip_id, "keypoints.parquet")
    proxy = _folder(settings.elite_dir, clip_id) / PROXY
    try:
        return _track(path, path.stat().st_mtime_ns, proxy if proxy.is_file() else None)
    except (ValueError, VideoReadError) as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"no usable keypoints: {exc}") from exc


@router.get(
    "/{clip_id}/video",
    response_class=FileResponse,
    responses={200: {"content": {"video/mp4": {}}}, 206: {"description": "range"}},
)
def elite_video(clip_id: str, settings: Config) -> FileResponse:
    return FileResponse(_file(settings.elite_dir, clip_id, PROXY), media_type="video/mp4")
