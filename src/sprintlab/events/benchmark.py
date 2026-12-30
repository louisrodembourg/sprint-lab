"""Event-detection benchmark on synthetic block starts with known event times.

This measures the *algorithm* (outlier removal, onset fitting, contact detection, filtering) with
controlled keypoint noise, on the "realistic" generator (keypoint dropouts, heel lift, raised
pedals, posture-dependent bounding box, toe drift during the push). Every trial is a different start
(``random_truth``). It is a lower bound of the real error: real-video validation against
hand-labelled events (docs/annotation-guide.md) is reported separately.

Seeds are split: thresholds and rules are chosen on ``DEV_SEED``, published numbers come from
``TEST_SEED``, never used to choose anything.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from sprintlab.events.detect import EventDetectionError, detect_start
from sprintlab.events.synthetic import random_truth, synthetic_start
from sprintlab.signal.clean import clean_pose

EVENTS = ("first_movement", "rear_foot_off", "front_foot_off", "touchdown", "toe_off")
DEV_SEED = 1000
TEST_SEED = 5000
#: Largest drift of the toe point before the foot leaves (statures): 0.02-0.05 on two real 240 fps
#: starts (ADR 0021).
MAX_TOE_DRIFT = 0.05


@dataclass(frozen=True, slots=True)
class EventError:
    event: str
    n: int  # events found
    expected: int  # events that exist in the simulated starts
    bias_ms: float | None  # None when no event was found
    sd_ms: float | None
    max_abs_ms: float | None


def run(
    n_trials: int = 20,
    fps: float = 60.0,
    seed: int = TEST_SEED,
    glitch_rate: float = 0.0,
    max_toe_drift: float = MAX_TOE_DRIFT,
) -> list[EventError]:
    """Errors over ``n_trials`` varied starts (seeds ``seed``, ``seed + 1``...).

    A start the detector rejects counts as missed events, never as a shorter benchmark.
    """
    errors: dict[str, list[float]] = {e: [] for e in EVENTS}
    expected = dict.fromkeys(EVENTS, 0)
    for k in range(seed, seed + n_trials):
        rng = np.random.default_rng(k)
        truth = random_truth(rng)
        direction = int(rng.choice([-1, 1]))
        front = str(rng.choice(["left", "right"]))
        noise_px = float(rng.uniform(0.5, 2.0))
        drift, angle = rng.uniform(0, max_toe_drift), rng.uniform(0, 2 * np.pi)
        raw = synthetic_start(
            truth,
            fps=fps,
            duration=2.3,
            direction=direction,
            front=front,
            noise_px=noise_px,
            seed=k,
            realistic=True,
            glitch_rate=glitch_rate,
            toe_drift=(float(drift * np.cos(angle)), float(drift * np.sin(angle))),
        )
        single = {
            "first_movement": truth.t_move,
            "rear_foot_off": truth.t_rear_off,
            "front_foot_off": truth.t_front_off,
        }
        for name in EVENTS:
            expected[name] += 1 if name in single else len(truth.contacts)
        filtered, _ = clean_pose(raw, cutoff=15.0)
        unfiltered, _ = clean_pose(raw, lowpass=False)
        try:
            ev = detect_start(filtered, unfiltered=unfiltered)
        except EventDetectionError:
            continue
        for name, true_t in single.items():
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
                n=len(errs),
                expected=expected[name],
                bias_ms=round(float(e.mean()), 1) if errs else None,
                sd_ms=round(float(e.std()), 1) if errs else None,
                max_abs_ms=round(float(np.abs(e).max()), 1) if errs else None,
            )
        )
    return out


def to_markdown(results: list[EventError], fps: float) -> str:
    lines = [
        f"1 frame = {1000 / fps:.1f} ms",
        "",
        "| event | found | bias (ms) | sd (ms) | max abs error (ms) |",
        "|---|---|---|---|---|",
    ]
    for r in results:
        if r.bias_ms is None:
            lines.append(f"| {r.event} | 0/{r.expected} | — | — | — |")
        else:
            found = f"{r.n}/{r.expected}"
            lines.append(f"| {r.event} | {found} | {r.bias_ms:+.1f} | {r.sd_ms} | {r.max_abs_ms} |")
    return "\n".join(lines)


def save(
    results: list[EventError],
    path: Path,
    fps: float,
    n_trials: int,
    seed: int = TEST_SEED,
    glitch_rate: float = 0.0,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "fps": fps,
        "n_trials": n_trials,
        "seed": seed,
        "glitch_rate": glitch_rate,
        "results": [asdict(r) for r in results],
    }
    path.write_text(json.dumps(payload, indent=2) + "\n")
    return path
