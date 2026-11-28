"""Pre-analysis quality control of a sprint-start video against the capture protocol.

Checks are deliberately conservative: a ``fail`` means the video cannot support the analysis, a
``warn`` means some metrics will carry lower confidence. Thresholds on sharpness and brightness are
**provisional heuristics** (they depend on scene content) and must be recalibrated on real sessions.
"""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path

import numpy as np
from pydantic import BaseModel, ConfigDict, computed_field

from sprintlab.io.video import UInt8Array, VideoProbe, iter_gray_frames, probe_video

# --- thresholds (see docs/capture-protocol.md) ---
FPS_OK = 55.0  # 60 fps target
FPS_MIN = 24.0  # below this, contact/flight times are meaningless
JITTER_WARN = 0.05
DROPPED_RATIO_WARN = 0.02
SHORT_SIDE_OK = 720
SHORT_SIDE_MIN = 480
DURATION_MIN_S = 2.0
DURATION_WARN_S = 30.0
BRIGHTNESS_DARK = 60.0
BRIGHTNESS_BRIGHT = 220.0
SHARPNESS_WARN = 20.0  # provisional
QC_SAMPLE_TARGET = 60
QC_TARGET_HEIGHT = 360


class Status(StrEnum):
    OK = "ok"
    WARN = "warn"
    FAIL = "fail"

    @property
    def rank(self) -> int:
        return {Status.OK: 0, Status.WARN: 1, Status.FAIL: 2}[self]


class Check(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    status: Status
    value: int | float | str
    message: str


class QCReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    probe: VideoProbe
    checks: list[Check]

    @computed_field  # type: ignore[prop-decorator]
    @property
    def verdict(self) -> Status:
        return max((c.status for c in self.checks), key=lambda s: s.rank, default=Status.OK)


def downscale(gray: UInt8Array, target_height: int = QC_TARGET_HEIGHT) -> np.ndarray:
    """Area-average downscale by an integer factor so that sharpness is resolution-independent."""
    k = max(1, gray.shape[0] // target_height)
    h, w = (gray.shape[0] // k) * k, (gray.shape[1] // k) * k
    img = gray[:h, :w].astype(np.float32)
    return img.reshape(h // k, k, w // k, k).mean(axis=(1, 3))


def sharpness(gray: UInt8Array) -> float:
    """Variance of the 4-neighbour Laplacian on the downscaled image (higher = sharper)."""
    img = downscale(gray)
    if img.shape[0] < 3 or img.shape[1] < 3:
        return 0.0
    lap = img[:-2, 1:-1] + img[2:, 1:-1] + img[1:-1, :-2] + img[1:-1, 2:] - 4.0 * img[1:-1, 1:-1]
    return float(lap.var())


def _fps_check(p: VideoProbe) -> Check:
    fps = p.measured_fps
    if fps >= FPS_OK:
        return Check(name="fps", status=Status.OK, value=round(fps, 2), message="frame rate OK")
    if fps >= FPS_MIN:
        ms = 1000.0 / fps
        return Check(
            name="fps",
            status=Status.WARN,
            value=round(fps, 2),
            message=f"{fps:.0f} fps: contact/flight times resolved to ±{ms:.0f} ms only"
            " (60 fps advised)",
        )
    return Check(
        name="fps",
        status=Status.FAIL,
        value=round(fps, 2),
        message=f"{fps:.0f} fps is too low for temporal metrics (min {FPS_MIN:.0f})",
    )


def _timing_checks(p: VideoProbe) -> list[Check]:
    checks = []
    jitter_status = Status.OK if p.fps_jitter <= JITTER_WARN else Status.WARN
    checks.append(
        Check(
            name="fps_jitter",
            status=jitter_status,
            value=round(p.fps_jitter, 4),
            message="constant frame rate"
            if jitter_status is Status.OK
            else "variable frame rate: handled through timestamps;"
            " check stabilisation and low light",
        )
    )
    ratio = p.dropped_frames / max(p.n_frames + p.dropped_frames, 1)
    checks.append(
        Check(
            name="dropped_frames",
            status=Status.OK if ratio <= DROPPED_RATIO_WARN else Status.WARN,
            value=p.dropped_frames,
            message=f"{p.dropped_frames} estimated dropped frames ({ratio:.1%})",
        )
    )
    return checks


def _geometry_checks(p: VideoProbe) -> list[Check]:
    w, h = p.display_size
    short = min(w, h)
    if short >= SHORT_SIDE_OK:
        res = Status.OK
    elif short >= SHORT_SIDE_MIN:
        res = Status.WARN
    else:
        res = Status.FAIL
    checks = [
        Check(name="resolution", status=res, value=f"{w}x{h}", message=f"short side {short}px"),
        Check(
            name="orientation",
            status=Status.OK if p.is_landscape else Status.WARN,
            value="landscape" if p.is_landscape else "portrait",
            message="landscape"
            if p.is_landscape
            else "portrait: too narrow to cover several steps",
        ),
    ]
    if p.duration_s < DURATION_MIN_S:
        dur = Status.FAIL
    elif p.duration_s > DURATION_WARN_S:
        dur = Status.WARN
    else:
        dur = Status.OK
    checks.append(
        Check(
            name="duration",
            status=dur,
            value=round(p.duration_s, 2),
            message=f"{p.duration_s:.1f} s"
            f" (expected {DURATION_MIN_S:.0f} to {DURATION_WARN_S:.0f} s)",
        )
    )
    checks.append(
        Check(
            name="audio",
            status=Status.OK if p.has_audio else Status.WARN,
            value="yes" if p.has_audio else "no",
            message="audio track present"
            if p.has_audio
            else "no audio: clap-based start timing unavailable",
        )
    )
    return checks


def _image_checks(path: Path, p: VideoProbe) -> list[Check]:
    every = max(1, p.n_frames // QC_SAMPLE_TARGET)
    sharp, bright = [], []
    for _, _, gray in iter_gray_frames(path, every=every):
        sharp.append(sharpness(gray))
        bright.append(float(gray.mean()))
    if not sharp:
        return [
            Check(
                name="frames",
                status=Status.FAIL,
                value=0,
                message="no decodable frame: image checks impossible",
            )
        ]
    s_med, b_med = float(np.median(sharp)), float(np.median(bright))
    if b_med < BRIGHTNESS_DARK:
        b_status, b_msg = Status.WARN, "underexposed: expect motion blur, film with more light"
    elif b_med > BRIGHTNESS_BRIGHT:
        b_status, b_msg = Status.WARN, "overexposed: lock exposure"
    else:
        b_status, b_msg = Status.OK, "exposure OK"
    s_status = Status.OK if s_med >= SHARPNESS_WARN else Status.WARN
    return [
        Check(name="brightness", status=b_status, value=round(b_med, 1), message=b_msg),
        Check(
            name="sharpness",
            status=s_status,
            value=round(s_med, 1),
            message="image sharp enough"
            if s_status is Status.OK
            else "blurry image (provisional threshold): check focus lock and lighting",
        ),
    ]


def assess_video(path: Path) -> QCReport:
    """Run every quality check on ``path``."""
    probe = probe_video(path)
    checks = [_fps_check(probe), *_timing_checks(probe), *_geometry_checks(probe)]
    checks += _image_checks(path, probe)
    return QCReport(probe=probe, checks=checks)
