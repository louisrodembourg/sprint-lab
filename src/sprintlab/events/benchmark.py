"""Event-detection benchmark on synthetic block starts with known event times.

This measures the *algorithm* (onset fitting, contact detection, filtering) with controlled
keypoint noise, on the "realistic" generator (keypoint dropouts, heel lift, raised pedals,
posture-dependent bounding box). It is a lower bound of the real error: real-video validation
against hand-labelled events (docs/annotation-guide.md) is reported separately.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from sprintlab.events.detect import detect_start
from sprintlab.events.synthetic import StartTruth, synthetic_start
from sprintlab.signal.clean import clean_pose

EVENTS = ("first_movement", "rear_foot_off", "front_foot_off", "touchdown", "toe_off")


@dataclass(frozen=True, slots=True)
class EventError:
    event: str
    n: int
    bias_ms: float
    sd_ms: float
    max_abs_ms: float


def run(n_trials: int = 20, fps: float = 60.0, seed: int = 100) -> list[EventError]:
    truth = StartTruth()
    errors: dict[str, list[float]] = {e: [] for e in EVENTS}
    for k in range(n_trials):
        rng = np.random.default_rng(seed + k)
        raw = synthetic_start(
            truth,
            fps=fps,
            direction=int(rng.choice([-1, 1])),
            front=str(rng.choice(["left", "right"])),
            noise_px=float(rng.uniform(0.5, 2.0)),
            seed=k,
            realistic=True,
        )
        filtered, _ = clean_pose(raw, cutoff=15.0)
        unfiltered, _ = clean_pose(raw, lowpass=False)
        ev = detect_start(filtered, unfiltered=unfiltered)
        for name, true_t in (
            ("first_movement", truth.t_move),
            ("rear_foot_off", truth.t_rear_off),
            ("front_foot_off", truth.t_front_off),
        ):
            found = ev.get(name)  # type: ignore[arg-type]
            if found is not None:
                errors[name].append(found.t - true_t)
        for contact, (_, td, to) in zip(ev.contacts, truth.contacts, strict=False):
            errors["touchdown"].append(contact.touchdown.t - td)
            errors["toe_off"].append(contact.toe_off.t - to)
    out = []
    for name, errs in errors.items():
        e = np.array(errs) * 1000
        out.append(
            EventError(
                event=name,
                n=int(e.size),
                bias_ms=round(float(e.mean()), 1),
                sd_ms=round(float(e.std()), 1),
                max_abs_ms=round(float(np.abs(e).max()), 1),
            )
        )
    return out


def to_markdown(results: list[EventError], fps: float) -> str:
    lines = [
        f"1 frame = {1000 / fps:.1f} ms",
        "",
        "| event | n | bias (ms) | sd (ms) | max abs error (ms) |",
        "|---|---|---|---|---|",
    ]
    lines += [
        f"| {r.event} | {r.n} | {r.bias_ms:+.1f} | {r.sd_ms} | {r.max_abs_ms} |" for r in results
    ]
    return "\n".join(lines)


def save(results: list[EventError], path: Path, fps: float, n_trials: int) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"fps": fps, "n_trials": n_trials, "results": [asdict(r) for r in results]}
    path.write_text(json.dumps(payload, indent=2) + "\n")
    return path
