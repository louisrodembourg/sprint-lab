"""Build docs/assets/presentation.webp from one analysed clip of the author.

Every number on screen is read from the clip's report.json; nothing is typed by hand.

    uv run --with pillow python scripts/make_presentation.py VIDEO ANALYSIS_DIR [--out FILE]
"""

from __future__ import annotations

import argparse
import io
import json
import math
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from sprintlab.io.keypoints import PoseSequence
from sprintlab.io.video import iter_bgr_frames
from sprintlab.pose.skeleton import LINKS, side_of
from sprintlab.signal.clean import clean_pose

W, H = 1280, 720  # drawing canvas
FACE = {"nose", "left_eye", "right_eye", "left_ear", "right_ear"}  # clutter at this size
OUT = (720, 405)  # published size
FPS = 12
MAX_BYTES = 2_000_000  # the pre-commit hook refuses files above 2048 kB
FONT = "/System/Library/Fonts/SFNS.ttf"
BG = (10, 16, 14)
WHITE, GREY = (255, 255, 255), (176, 186, 180)
YELLOW, GREEN = (255, 224, 70), (110, 205, 125)
SIDE = {"left": (70, 170, 255), "right": (255, 138, 50), "center": (255, 255, 255)}


def font(size: int, weight: str = "Regular") -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(FONT, size)
    f.set_variation_by_name(weight)
    return f


class Clip:
    """The frames of the start, their cleaned keypoints and the report."""

    def __init__(self, video: Path, analysis: Path) -> None:
        self.report: dict[str, Any] = json.loads((analysis / "report.json").read_text())
        poses, _ = clean_pose(PoseSequence.from_parquet(analysis / "keypoints.parquet"))
        self.t, self.xy, self.names = poses.t, poses.xy, list(poses.keypoint_names)
        self.events = {(e["name"], e["step"]): e for e in self.report["events"]["events"]}
        self.metrics = {m["metric_id"]: m for m in self.report["metrics"]}
        self.contacts = self.report["events"]["contacts"]
        self.t0 = self.events["first_movement", None]["t"] - 0.25
        self.t1 = self.contacts[-1]["toe_off"]["t"] + 0.03
        lo, hi = self.at(self.t0), self.at(self.t1)
        self.frames: dict[int, np.ndarray] = {}
        for i, _t, image in iter_bgr_frames(video):
            if lo <= i <= hi:
                self.frames[i] = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
            if i > hi:
                break
        hips = np.nanmean(self.xy[lo : hi + 1, [self.k("left_hip"), self.k("right_hip")]], axis=1)
        toes = np.nanmax(
            self.xy[lo : hi + 1, [self.k("left_big_toe"), self.k("right_big_toe")], 1], 1
        )
        kernel = np.hanning(121) / np.hanning(121).sum()

        def smooth(v: np.ndarray) -> np.ndarray:
            return np.convolve(np.pad(v, 60, mode="edge"), kernel, mode="valid")

        self.lo, self.hip_x, self.ground = lo, smooth(hips[:, 0]), smooth(toes)

    def k(self, name: str) -> int:
        return self.names.index(name)

    def at(self, t: float) -> int:
        return int(np.argmin(np.abs(self.t - t)))


class View:
    """A 16:9 window of a frame, enlarged to the canvas."""

    def __init__(self, clip: Clip, i: int, height: float, x: float, y: float) -> None:
        self.clip, self.i, self.s = clip, i, H / height
        image = clip.frames[i]
        self.x = float(np.clip(x, 0, image.shape[1] - height * W / H))
        self.y = float(np.clip(y, 0, image.shape[0] - height))
        m = np.array([[self.s, 0, -self.x * self.s], [0, self.s, -self.y * self.s]])
        self.image = cv2.warpAffine(image, m, (W, H), flags=cv2.INTER_CUBIC)
        self.soften()

    def p(self, name: str) -> np.ndarray:
        x, y = self.clip.xy[self.i, self.clip.k(name)]
        return np.array([(x - self.x) * self.s, (y - self.y) * self.s])

    def mid(self, part: str) -> np.ndarray:
        return (self.p(f"left_{part}") + self.p(f"right_{part}")) / 2

    def soften(self) -> None:
        """Blur the background: the runner stands out, and grass texture does not compress."""
        unit = self.clip.report["events"]["body_height_px"] * self.s
        mask = np.zeros((H, W), np.uint8)
        for a, b in LINKS:
            pa, pb = self.p(a), self.p(b)
            if not (np.isnan(pa).any() or np.isnan(pb).any()):
                ends = [tuple(int(v) for v in q) for q in (pa, pb)]
                cv2.line(mask, ends[0], ends[1], 255, max(int(0.13 * unit), 1), cv2.LINE_AA)
        soft = cv2.GaussianBlur(mask, (0, 0), 0.03 * unit)[..., None] / 255.0
        back = cv2.GaussianBlur(self.image, (0, 0), 6) * 0.88
        self.image = (self.image * soft + back * (1 - soft)).astype(np.uint8)

    def skeleton(self, alpha: float = 1.0) -> None:
        layer = self.image.copy()
        for a, b in LINKS:
            if a in FACE or b in FACE:
                continue
            pa, pb = self.p(a), self.p(b)
            if np.isnan(pa).any() or np.isnan(pb).any():
                continue
            side = side_of(a) if side_of(a) != "center" else side_of(b)
            fixed = [tuple(int(v * 16) for v in q) for q in (pa, pb)]
            cv2.line(layer, fixed[0], fixed[1], SIDE[side], 4, cv2.LINE_AA, 4)
            for q in fixed:
                cv2.circle(layer, q, 5 * 16, SIDE[side], -1, cv2.LINE_AA, 4)
        self.image = cv2.addWeighted(layer, alpha, self.image, 1 - alpha, 0)

    def arc(self, centre: np.ndarray, a: np.ndarray, b: np.ndarray, r: int) -> None:
        """Angle at ``centre`` between the directions of ``a`` and ``b`` (the short way round)."""
        start = math.degrees(math.atan2(*(a - centre)[::-1]))
        end = math.degrees(math.atan2(*(b - centre)[::-1]))
        end = start + (end - start + 180) % 360 - 180
        c = tuple(int(v) for v in centre)
        cv2.ellipse(self.image, c, (r, r), 0, start, end, YELLOW, 5, cv2.LINE_AA)


def shade(image: np.ndarray, side: str, start: float, strength: float = 1.0) -> np.ndarray:
    """Fade ``image`` to the background colour towards ``side`` from ``start`` (share)."""
    n = W if side == "right" else H
    ramp = np.clip((np.arange(n) / n - start) / 0.22, 0, 1) * strength
    ramp = ramp[None, :, None] if side == "right" else ramp[:, None, None]
    return (image * (1 - ramp) + np.array(BG) * ramp).astype(np.uint8)


def text(
    im: Image.Image, xy: tuple[float, float], s: str, f: Any, fill: Any, a: float = 1, anchor="ls"
) -> None:
    layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).text(
        xy, s, font=f, fill=(*fill, int(255 * np.clip(a, 0, 1))), anchor=anchor
    )
    im.paste(Image.alpha_composite(im.convert("RGBA"), layer).convert("RGB"))


class Film:
    def __init__(self) -> None:
        self.frames: list[Image.Image] = []
        self.ms: list[int] = []

    def add(self, im: Image.Image, ms: float = 1000 / FPS, fade: float = 1.0) -> None:
        if fade < 1:
            im = Image.blend(Image.new("RGB", im.size, BG), im, max(fade, 0))
        self.frames.append(im.resize(OUT, Image.Resampling.LANCZOS))
        self.ms.append(round(ms))


def run_view(clip: Clip, t: float, height: float, lead: float, floor: float) -> View:
    i = clip.at(t)
    j = min(i - clip.lo, len(clip.hip_x) - 1)
    width = height * W / H
    return View(clip, i, height, clip.hip_x[j] - lead * width, clip.ground[j] - floor * height)


def ease(x: float) -> float:
    x = float(np.clip(x, 0, 1))
    return x * x * (3 - 2 * x)


def title(film: Film, clip: Clip, slow: float = 2.5) -> None:
    n = int((clip.t1 - clip.t0) * slow * FPS)
    for f in range(n):
        v = run_view(clip, clip.t0 + f / FPS / slow, 560, 0.42, 0.66)
        v.skeleton(ease((f - 6) / 10))
        im = Image.fromarray(shade(v.image, "bottom", 0.62, 0.92))
        a = ease((f - 3) / 8)
        text(im, (56, 610), "Sprint Lab", font(92, "Bold"), WHITE, a)
        text(
            im,
            (60, 662),
            "A coach's eye on your sprint start, from one phone video.",
            font(31),
            WHITE,
            a,
        )
        film.add(im, fade=min((f + 1) / 6, (n - f) / 5))


def measure(film: Film, clip: Clip) -> None:
    lo, hi = clip.report["events"]["set_window"]
    v = View(clip, clip.at((max(lo, clip.t0) + hi) / 2), 372, 18, 628)
    v.skeleton()
    front = clip.report["events"]["front_leg"]
    rear = "right" if front == "left" else "left"
    rows = [
        ("Front knee", "set_front_knee_angle"),
        ("Rear knee", "set_rear_knee_angle"),
        ("Trunk", "set_trunk_angle"),
    ]
    for shown in range(len(rows) + 1):
        if shown in (1, 2):
            s = front if shown == 1 else rear
            v.arc(v.p(f"{s}_knee"), v.p(f"{s}_hip"), v.p(f"{s}_ankle"), 40)
        elif shown == 3:
            hip = v.mid("hip")
            cv2.line(
                v.image,
                tuple(hip.astype(int)),
                (int(hip[0]) + 230, int(hip[1])),
                YELLOW,
                2,
                cv2.LINE_AA,
            )
            v.arc(hip, hip + np.array([1.0, 0.0]), v.mid("shoulder"), 200)
        base = Image.fromarray(shade(v.image, "right", 0.60))
        steps = 6 if shown else 5
        for f in range(steps):
            im = base.copy()
            text(im, (850, 150), "It finds the body,", font(42, "Bold"), WHITE)
            text(im, (850, 200), "then measures it.", font(42, "Bold"), WHITE)
            for r, (label, metric) in enumerate(rows[:shown]):
                a = ease((f + 1) / steps) if r == shown - 1 else 1.0
                m, y = clip.metrics[metric], 290 + r * 125
                text(im, (850, y), label, font(27), GREY, a)
                number = f"{m['value']:.0f}°"
                text(im, (850, y + 62), number, font(64, "Bold"), YELLOW, a)
                x = 862 + font(64, "Bold").getlength(number)
                text(im, (x, y + 62), f"± {m['uncertainty']:.0f}°", font(27), GREY, a)
            last = f == steps - 1
            hold = 1700 if shown == len(rows) else 450
            film.add(im, hold if last else 1000 / FPS, fade=(f + 1) / steps if not shown else 1)


def contacts(film: Film, clip: Clip, slow: float = 4.0) -> None:
    t0, t1 = clip.events["first_movement", None]["t"] + 0.1, clip.t1
    x0, x1, y = 60, W - 60, 640
    n = int((t1 - t0) * slow * FPS)
    source = clip.report["events"]["fps"]
    error = clip.metrics["contact_time_1"]["uncertainty"] * 1000
    headline = f"Every ground contact, timed to ±{error:.0f} ms."

    def px(t: float) -> float:
        return x0 + (t - t0) / (t1 - t0) * (x1 - x0)

    for f in range(n + 1):
        t = min(t0 + f / FPS / slow, t1)
        v = run_view(clip, t, 560, 0.42, 0.60)
        v.skeleton()
        im = Image.fromarray(shade(v.image, "bottom", 0.60))
        d = ImageDraw.Draw(im)
        text(im, (x0, 590), headline, font(36, "Bold"), WHITE)
        text(im, (x1, 590), f"{source:.0f} fps, slowed {slow:.0f}×", font(24), GREY, anchor="rs")  # noqa: RUF001
        d.line([(x0, y), (x1, y)], fill=(60, 74, 68), width=4)
        for c in clip.contacts:
            a, b = c["touchdown"]["t"], c["toe_off"]["t"]
            if t < a:
                continue
            d.rounded_rectangle(
                [px(a), y - 15, max(px(min(t, b)), px(a) + 6), y + 15], 6, fill=SIDE[c["side"]]
            )
            value = clip.metrics[f"contact_time_{c['step']}"]["value"]
            if t >= b:
                centre = (px(a) + px(b)) / 2
                text(
                    im,
                    (centre, y + 52),
                    f"{value * 1000:.0f} ms",
                    font(29, "Bold"),
                    WHITE,
                    anchor="ms",
                )
        d.line([(px(t), y - 28), (px(t), y + 28)], fill=WHITE, width=4)
        film.add(im, 1500 if f == n else 1000 / FPS, fade=min((f + 1) / 5, 1))


TITLES = {
    ("gc1_trunk_angle_to", "above"): ("Stay lower for longer", "Trunk angle at first toe-off")
}


def advice(film: Film, clip: Clip) -> None:
    top = clip.report["advice"][0]
    head, sub = TITLES[top["metric_id"], top["direction"]]
    i = clip.at(clip.contacts[0]["toe_off"]["t"])
    hip = np.nanmean(clip.xy[i, [clip.k("left_hip"), clip.k("right_hip")]], axis=0)
    v = View(clip, i, 440, hip[0] - 250, hip[1] - 215)
    v.skeleton()
    h = v.mid("hip")
    cv2.line(v.image, tuple(h.astype(int)), (int(h[0]) + 170, int(h[1])), YELLOW, 2, cv2.LINE_AA)
    v.arc(h, h + np.array([1.0, 0.0]), v.mid("shoulder"), 95)
    base = Image.fromarray(shade(v.image, "right", 0.40))
    x0, x1, y = 740, 1200, 420
    low, high = 30.0, 70.0
    mean, sd, value = top["elite_mean"], top["elite_sd"], top["value"]

    def px(a: float) -> float:
        return x0 + (a - low) / (high - low) * (x1 - x0)

    n = 14
    for f in range(n + 1):
        im = base.copy()
        d = ImageDraw.Draw(im)
        text(im, (700, 150), "Then it tells you", font(42, "Bold"), WHITE)
        text(im, (700, 200), "what to fix first.", font(42, "Bold"), WHITE)
        d.rounded_rectangle([700, 245, 1240, 560], 18, fill=(24, 34, 30))
        text(im, (740, 308), head, font(38, "Bold"), WHITE)
        text(im, (740, 345), sub, font(25), GREY)
        d.line([(x0, y), (x1, y)], fill=(70, 86, 78), width=5)
        d.rounded_rectangle([px(mean - sd), y - 13, px(mean + sd), y + 13], 6, fill=GREEN)
        text(im, (px(mean), y + 50), f"reference {mean:.0f}°", font(25), GREEN, anchor="ms")
        a = ease((f - 3) / 8)
        d.ellipse([px(value) - 13, y - 13, px(value) + 13, y + 13], fill=SIDE["right"])
        text(im, (px(value), y + 50), f"me {value:.0f}°", font(25, "Bold"), SIDE["right"], a, "ms")
        note = "block starts" if "blocks" in top["reference_start_types"] else "same start type"
        text(
            im,
            (740, 530),
            f"Reference: {note}, {top['sources'][0].split(')')[0]})",
            font(21),
            GREY,
            a,
        )
        film.add(im, 2300 if f == n else 1000 / FPS, fade=min((f + 1) / 5, 1))


def cards(film: Film) -> None:
    def fade_in(lines: list[tuple[int, str, Any, Any]], hold: int) -> None:
        full = Image.new("RGB", (W, H), BG)
        for y, s, f, c in lines:
            text(full, (W / 2, y), s, f, c, anchor="ms")
        for f in range(1, 6):
            film.add(full, hold if f == 5 else 1000 / FPS, fade=f / 5)

    fade_in(
        [
            (340, "And when the video is not good enough,", font(46, "Bold"), WHITE),
            (405, "it says so instead of guessing.", font(46, "Bold"), YELLOW),
        ],
        2000,
    )
    fade_in(
        [
            (330, "Sprint Lab", font(110, "Bold"), WHITE),
            (400, "github.com/louisrodembourg/sprint-lab", font(34), GREY),
            (460, "RTMPose · Python · FastAPI · React", font(28), GREY),
        ],
        2600,
    )


def save(film: Film, out: Path) -> None:
    """Best quality (bisection) whose file stays below ``MAX_BYTES``."""

    def encode(quality: int) -> bytes:
        buffer = io.BytesIO()
        options = {"duration": film.ms, "loop": 0, "quality": quality, "method": 4}
        first, *rest = film.frames
        first.save(buffer, "WEBP", save_all=True, append_images=rest, **options)
        return buffer.getvalue()

    low, high, best = 20, 85, b""
    while low <= high:
        quality = (low + high) // 2
        data = encode(quality)
        print(f"quality {quality}: {len(data) / 1e6:.2f} MB", flush=True)
        if len(data) <= MAX_BYTES:
            best, low = data, quality + 1
        else:
            high = quality - 1
    if not best:
        raise SystemExit(f"above {MAX_BYTES} bytes even at the lowest quality")
    out.write_bytes(best)
    print(f"{out}: {len(film.frames)} frames, {sum(film.ms) / 1000:.1f} s")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("analysis", type=Path, help="folder written by `sprintlab analyze`")
    parser.add_argument("--out", type=Path, default=Path("docs/assets/presentation.webp"))
    args = parser.parse_args()
    clip, film = Clip(args.video, args.analysis), Film()
    title(film, clip)
    measure(film, clip)
    contacts(film, clip)
    advice(film, clip)
    cards(film)
    save(film, args.out)


if __name__ == "__main__":
    main()
