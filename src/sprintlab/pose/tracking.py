"""Select the athlete among all detected people (other lanes, coaches, spectators).

Detections are linked into tracks by bounding-box overlap between consecutive frames. The athlete
is the track that is present longest, largest in the image and whose **limbs move the most**
relative to body size: limb motion separates a sprinter (or a treadmill runner) from a larger but
static coach or spectator. Tracks whose box is mostly cut by the image border are penalised.

Limb motion is how fast a person moves *when they move* (ADR 0016): a sprinter holds the set
position for most of a clip, so any statistic over all frames (median, percentile) lets a runner
crossing the image for 2 s win over the athlete visible for 20 s (seen on real footage).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

from sprintlab.pose.base import Detection, FloatArray

IOU_LINK = 0.3
#: Only keypoints above this confidence count for limb motion (hallucinated joints jitter).
MOTION_MIN_CONF = 0.5
#: Keypoints are compared this far apart in time, not frame to frame: per-frame keypoint jitter
#: does not shrink with the frame rate, so a fixed lag keeps speeds comparable at 30 and 240 fps.
MOTION_LAG_S = 0.1
#: A sample counts as moving above this mean keypoint speed (body heights per second). A still
#: athlete's keypoint jitter is ~0.1 h/s over the lag; a sprinter's limbs exceed 2 h/s.
MOVING_SPEED_H = 0.5
#: Movement must last this long without interruption (seconds): single-frame spikes (left/right
#: swaps, a bad link while two people overlap) never do, however frequent.
MIN_MOVING_S = 0.3
#: Tracks (longest x largest, and best scored) from which stitched chains are scored.
CHAIN_SEEDS = 10
#: A run of movement goes on across a missing sample up to this many frame periods (a detection
#: lost on every other frame in motion blur); longer dropouts break it.
RUN_MAX_STEP_PERIODS = 2.5
MAX_GAP_FRAMES = 5
STITCH_MAX_GAP_FRAMES = 15
STITCH_MAX_OVERLAP_FRAMES = 5
STITCH_MAX_CENTER_DIST = 0.5  # in body heights
STITCH_HEIGHT_RATIO = (0.7, 1.4)


def iou(a: FloatArray, b: FloatArray) -> float:
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x1 - x0) * max(0.0, y1 - y0)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return float(inter / union) if union > 0 else 0.0


@dataclass
class Track:
    track_id: int
    frames: list[int] = field(default_factory=list)
    detections: list[Detection] = field(default_factory=list)

    @property
    def last_bbox(self) -> FloatArray:
        return self.detections[-1].bbox

    def limb_motion(self, times: FloatArray, period: float) -> float:
        """Median speed of *confident* keypoints while the person moves, in body heights per
        second, over continuous movements of at least ``MIN_MOVING_S``; 0 when there is none.

        ``times`` are the clip's frame times (real seconds, increasing) indexed by frame and
        ``period`` its frame period. Each detection is compared with the first one at least
        ``MOTION_LAG_S`` later (pairs more than twice the lag apart are skipped: detection gap).
        Low-confidence keypoints are ignored: on a partially visible or static person they are
        hallucinated and jitter from frame to frame, which would look like motion.
        """
        if len(self.detections) < 2:
            return 0.0
        t = times[np.asarray(self.frames)]
        j = np.arange(len(t))
        k = np.searchsorted(t, t + MOTION_LAG_S - 1e-9)
        ok = k < len(t)
        j, k = j[ok], k[ok]
        dt = t[k] - t[j]
        keep = dt <= 2 * MOTION_LAG_S
        j, k, dt = j[keep], k[keep], dt[keep]
        if j.size == 0:
            return 0.0
        kp = np.stack([d.keypoints for d in self.detections])
        sc = np.stack([d.scores for d in self.detections])
        heights = np.array([d.height for d in self.detections])
        both = (sc[j] >= MOTION_MIN_CONF) & (sc[k] >= MOTION_MIN_CONF)
        dist = np.linalg.norm(kp[k] - kp[j], axis=-1)
        n_ok = both.sum(axis=1)
        valid = n_ok > 0
        if not valid.any():
            return 0.0
        step = (dist * both).sum(axis=1)[valid] / n_ok[valid]
        speed = step / np.maximum(heights[j][valid], 1e-6) / dt[valid]
        # Only continuous runs of movement lasting MIN_MOVING_S count, so even frequent isolated
        # spikes never do. A run is broken where samples are missing for more than
        # RUN_MAX_STEP_PERIODS (detection dropout, no confident keypoint): two short movements on
        # either side of a dropout are never joined into one. Durations are in seconds.
        moving = speed > MOVING_SPEED_H
        t_of = t[j][valid]
        kept = np.zeros_like(moving)
        start: int | None = None
        for i in range(len(moving) + 1):
            goes_on = (
                i < len(moving)
                and moving[i]
                and start is not None
                and t_of[i] - t_of[i - 1] <= RUN_MAX_STEP_PERIODS * period
            )
            if goes_on:
                continue
            if start is not None and t_of[i - 1] - t_of[start] + period >= MIN_MOVING_S - 1e-9:
                kept[start:i] = True
            start = i if i < len(moving) and moving[i] else None
        if not kept.any():
            return 0.0
        return float(np.median(speed[kept]))

    def mean_confidence(self) -> float:
        return float(np.mean([d.scores.mean() for d in self.detections]))

    def border_fraction(self, image_size: tuple[int, int] | None) -> float:
        """Fraction of frames where the box touches the image border (truncated body)."""
        if image_size is None:
            return 0.0
        w, h = image_size
        margin = 2.0
        touches = [
            d.bbox[0] <= margin
            or d.bbox[1] <= margin
            or d.bbox[2] >= w - margin
            or d.bbox[3] >= h - margin
            for d in self.detections
        ]
        return float(np.mean(touches))

    def median_height(self) -> float:
        return float(np.median([d.height for d in self.detections]))

    def score(self, times: FloatArray, period: float, image_size: tuple[int, int] | None) -> float:
        """Presence x height x (limb motion + floor) x mean confidence x border penalty."""
        median_h = self.median_height()
        motion = (
            self.limb_motion(times, period) + 1e-3
        )  # floor so single-frame tracks still rank by size
        penalty = 1.0 - 0.8 * self.border_fraction(image_size)
        return len(self.frames) * median_h * motion * self.mean_confidence() * penalty


def build_tracks(per_frame: Sequence[Sequence[Detection]]) -> list[Track]:
    """Greedy IoU linking of detections across frames (gaps up to ``MAX_GAP_FRAMES``)."""
    tracks: list[Track] = []
    for frame_idx, detections in enumerate(per_frame):
        candidates = [t for t in tracks if frame_idx - t.frames[-1] <= MAX_GAP_FRAMES]
        pairs = sorted(
            (
                (iou(t.last_bbox, d.bbox), ti, di)
                for ti, t in enumerate(candidates)
                for di, d in enumerate(detections)
            ),
            reverse=True,
        )
        used_t: set[int] = set()
        used_d: set[int] = set()
        for overlap, ti, di in pairs:
            if overlap < IOU_LINK or ti in used_t or di in used_d:
                continue
            candidates[ti].frames.append(frame_idx)
            candidates[ti].detections.append(detections[di])
            used_t.add(ti)
            used_d.add(di)
        for di, d in enumerate(detections):
            if di not in used_d:
                tracks.append(Track(track_id=len(tracks), frames=[frame_idx], detections=[d]))
    return tracks


def select_athlete(
    per_frame: Sequence[Sequence[Detection]],
    times: Sequence[float],
    image_size: tuple[int, int] | None = None,
) -> list[Detection | None]:
    """The athlete's detection for every frame (``None`` where the athlete is not detected).

    ``times`` are the decoded-frame times (PTS) in **real** seconds (slow motion: video time x time
    scale), one per frame, used to measure limb speed. ``image_size`` is ``(width, height)``; when
    given, truncated tracks are penalised. Candidate tracks are extended with whole tracks that
    continue them (see ``stitch``) and the best chain wins; frames that no compatible track covers
    stay ``None`` rather than being guessed.
    """
    out: list[Detection | None] = [None] * len(per_frame)
    t = _increasing(np.asarray(times, dtype=np.float64), len(per_frame))
    steps = np.diff(t)
    period = float(np.median(steps)) if steps.size else 1.0
    tracks = build_tracks(per_frame)
    if not tracks:
        return out
    # Chains are scored, not single tracks: a dropout at block exit splits the athlete into a
    # still fragment and short moving ones, each of which alone may show no movement. Chains are
    # built from the longest / largest tracks and the best single tracks (stitching is quadratic).
    by_size = sorted(tracks, key=lambda tr: len(tr.frames) * tr.median_height())
    by_score = sorted(tracks, key=lambda tr: tr.score(t, period, image_size))
    seeds = {tr.track_id: tr for tr in by_size[-CHAIN_SEEDS:] + by_score[-CHAIN_SEEDS:]}
    chains = [stitch(seed, tracks) for seed in seeds.values()]
    best = max(chains, key=lambda chain: _merge(chain).score(t, period, image_size))
    for track in best:
        for frame_idx, det in zip(track.frames, track.detections, strict=True):
            out[frame_idx] = det
    return out


def _increasing(t: FloatArray, n: int) -> FloatArray:
    """``t`` checked against ``n`` frames; a duplicated / unordered PTS is replaced by the clip's
    mean PTS spacing (first to last frame), never by an assumed frame rate."""
    if t.shape != (n,):
        raise ValueError(f"{t.size} frame times for {n} frames")
    if n < 2 or np.all(np.diff(t) > 0):
        return t
    if t[-1] <= t[0]:
        raise ValueError("frame times do not increase over the clip")
    even: FloatArray = t[0] + np.arange(n) * (t[-1] - t[0]) / (n - 1)
    return even


def _merge(chain: Sequence[Track]) -> Track:
    """One track made of a stitched chain (fragments are in frame order, never overlapping)."""
    frames = [f for tr in chain for f in tr.frames]
    detections = [d for tr in chain for d in tr.detections]
    return Track(chain[0].track_id, frames, detections)


def _continues(a: Detection, b: Detection, gap_frames: int) -> bool:
    """``b`` plausibly follows ``a`` after ``gap_frames``: similar size, nearby centre."""
    if gap_frames < 1 or gap_frames > STITCH_MAX_GAP_FRAMES:
        return False
    ratio = b.height / max(a.height, 1e-6)
    if not STITCH_HEIGHT_RATIO[0] <= ratio <= STITCH_HEIGHT_RATIO[1]:
        return False
    dist = float(np.linalg.norm(a.center - b.center))
    return dist <= STITCH_MAX_CENTER_DIST * max(a.height, 1.0)


def _trim(track: Track, after: int | None = None, before: int | None = None) -> Track:
    """Frames of ``track`` strictly after ``after`` and/or strictly before ``before``."""
    pairs = [
        (f, d)
        for f, d in zip(track.frames, track.detections, strict=True)
        if (after is None or f > after) and (before is None or f < before)
    ]
    return Track(track.track_id, [f for f, _ in pairs], [d for _, d in pairs])


def stitch(best: Track, tracks: Sequence[Track]) -> list[Track]:
    """Chain ``best`` with tracks that continue it before/after a detection dropout.

    The IoU tracker splits the athlete's track when detection drops out for more than
    ``MAX_GAP_FRAMES`` (occlusion, blur), or when a duplicate box briefly opens a second track.
    A fragment is attached only if it starts (ends) at most ``STITCH_MAX_OVERLAP_FRAMES`` before
    (after) the chain's end (start) and at most ``STITCH_MAX_GAP_FRAMES`` after (before) it, with a
    similar size and position at the junction; overlapping frames are dropped from the fragment.
    Among several candidates the closest one in space wins.
    """
    chain = [best]
    used = {best.track_id}
    while True:
        first, last = chain[0], chain[-1]
        end, begin = last.frames[-1], first.frames[0]
        after = [
            trimmed
            for t in tracks
            if t.track_id not in used
            and t.frames[0] >= end - STITCH_MAX_OVERLAP_FRAMES
            and (trimmed := _trim(t, after=end)).frames
            and _continues(last.detections[-1], trimmed.detections[0], trimmed.frames[0] - end)
        ]
        before = [
            trimmed
            for t in tracks
            if t.track_id not in used
            and t.frames[-1] <= begin + STITCH_MAX_OVERLAP_FRAMES
            and (trimmed := _trim(t, before=begin)).frames
            and _continues(first.detections[0], trimmed.detections[-1], begin - trimmed.frames[-1])
        ]
        if not after and not before:
            return chain
        if after:
            nxt = min(after, key=lambda t: _dist(t.detections[0], last.detections[-1]))
            chain.append(nxt)
            used.add(nxt.track_id)
        if before:
            prv = min(before, key=lambda t: _dist(t.detections[-1], first.detections[0]))
            chain.insert(0, prv)
            used.add(prv.track_id)


def _dist(a: Detection, b: Detection) -> float:
    return float(np.linalg.norm(a.center - b.center))
