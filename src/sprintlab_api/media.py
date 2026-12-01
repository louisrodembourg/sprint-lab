"""Routes the web player needs: the browser video, the skeleton track and the metric catalogue."""

from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import FileResponse

from sprintlab.compare import aggregate
from sprintlab.elite_profile import load_profile, references
from sprintlab.io.keypoints import PoseSequence
from sprintlab.io.video import VideoReadError, probe_video
from sprintlab.metrics.core import REGISTRY
from sprintlab.norms import load_norms
from sprintlab.pose.skeleton import LINKS, side_of
from sprintlab.render import MIN_CONF
from sprintlab.signal.clean import clean_pose
from sprintlab_api.config import Settings, source_video
from sprintlab_api.schemas import CatalogEntry, PoseTrack, StartTypeIn

router = APIRouter(prefix="/api")
PROXY = "proxy.mp4"


def _settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


Config = Annotated[Settings, Depends(_settings)]


def _file(settings: Settings, clip_id: int, name: str) -> Path:
    path = settings.clip_dir(clip_id) / name
    if not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"clip {clip_id} has no {name}")
    return path


@router.get(
    "/clips/{clip_id}/video",
    response_class=FileResponse,
    responses={200: {"content": {"video/mp4": {}}}, 206: {"description": "range"}},
)
def clip_video(clip_id: int, settings: Config) -> FileResponse:
    """Browser-playable H.264 copy (original frame times); supports HTTP range requests."""
    return FileResponse(_file(settings, clip_id, PROXY), media_type="video/mp4")


def _side(name: str) -> Literal["left", "right", "center"]:
    side = side_of(name)
    return "left" if side == "left" else "right" if side == "right" else "center"


def _point(x: float, y: float, conf: float) -> tuple[float, float] | None:
    if conf < MIN_CONF or math.isnan(x) or math.isnan(y):
        return None
    return round(x, 1), round(y, 1)


@lru_cache(maxsize=16)
def _track(path: Path, mtime_ns: int, video: Path | None) -> PoseTrack:
    """Cached per file version (``mtime_ns``): the filter runs once per clip, not per request."""
    raw = PoseSequence.from_parquet(path)
    size = raw.meta.get("image_size")
    if size is None:
        if video is None:
            raise ValueError("unknown image size")
        size = probe_video(video).display_size
    clean, _ = clean_pose(raw)
    names = list(clean.keypoint_names)
    return PoseTrack(
        width=int(size[0]),
        height=int(size[1]),
        names=names,
        links=[(a, b) for a, b in LINKS if a in names and b in names],
        sides={n: _side(n) for n in names},
        frame=[int(f) for f in clean.frame],
        t=[round(float(t), 6) for t in clean.t],
        xy=[
            [_point(float(x), float(y), float(c)) for (x, y), c in zip(xy, conf, strict=True)]
            for xy, conf in zip(clean.xy, clean.conf, strict=True)
        ],
    )


@router.get("/clips/{clip_id}/keypoints")
def clip_keypoints(clip_id: int, settings: Config) -> PoseTrack:
    """The athlete's filtered keypoints, frame by frame, for the skeleton overlay."""
    # report.json is written last: before it exists, keypoints.parquet may be half written.
    _file(settings, clip_id, "report.json")
    path = _file(settings, clip_id, "keypoints.parquet")
    try:
        return _track(path, path.stat().st_mtime_ns, source_video(settings.clip_dir(clip_id)))
    except (ValueError, VideoReadError) as exc:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, f"no usable keypoints for clip {clip_id}: {exc}"
        ) from exc


@router.get("/catalog")
def catalog(start_type: StartTypeIn = "blocks") -> list[CatalogEntry]:
    """Every metric with its definition and the elite reference applicable to ``start_type``."""
    norms, transferred, from_video = references(start_type, load_norms(), load_profile())
    return [
        CatalogEntry(
            metric_id=spec.metric_id,
            name_en=spec.name_en,
            name_fr=spec.name_fr,
            phase=spec.phase,
            unit=spec.unit,
            definition=spec.definition,
            reference=aggregate(norms[spec.metric_id]) if norms.get(spec.metric_id) else None,
            transferred=spec.metric_id in transferred,
            from_video=spec.metric_id in from_video,
        )
        for spec in REGISTRY.values()
    ]
