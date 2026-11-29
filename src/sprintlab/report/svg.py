"""Static SVG line chart of the angle curves, with event markers (no plotting dependency).

Colours are CSS variables (``--series-1..3``) defined by the report page for light and dark mode;
the page adds a crosshair tooltip from the same data (``chart_data``).
"""

from __future__ import annotations

import math
from html import escape

from sprintlab.events.model import EventName, StartEvents
from sprintlab.report.model import Curve

W, H = 760, 300
LEFT, RIGHT, TOP, BOTTOM = 46, 128, 40, 36
Y_STEP = 30.0
MIN_LABEL_GAP = 44.0

_EVENT_LABELS: dict[EventName, tuple[str, str]] = {
    "first_movement": ("1st move", "1er mvt"),
    "front_foot_off": ("block exit", "sortie"),
}


def _nice_range(values: list[float]) -> tuple[float, float]:
    lo, hi = min(values), max(values)
    lo = math.floor(lo / Y_STEP) * Y_STEP
    hi = math.ceil(hi / Y_STEP) * Y_STEP
    return (lo, hi) if hi > lo else (lo - Y_STEP, hi + Y_STEP)


def markers(events: StartEvents, lang: str) -> list[tuple[float, str]]:
    """(time, label) of the events drawn on the chart."""
    i = 0 if lang == "en" else 1
    out = [(e.t, labels[i]) for name, labels in _EVENT_LABELS.items() if (e := events.get(name))]
    out += [(c.touchdown.t, f"TD{c.step}") for c in events.contacts]
    return sorted(out)


def line_chart(curves: list[Curve], events: StartEvents, lang: str = "en") -> str:
    """SVG markup (already escaped) of ``curves`` against time, events as vertical rules."""
    values = [v for c in curves for v in c.values if v is not None]
    if not curves or not curves[0].t or not values:
        return ""
    t0, t1 = curves[0].t[0], curves[0].t[-1]
    y0, y1 = _nice_range(values)
    pw, ph = W - LEFT - RIGHT, H - TOP - BOTTOM

    def x(t: float) -> float:
        return LEFT + (t - t0) / max(t1 - t0, 1e-9) * pw

    def y(v: float) -> float:
        return TOP + (y1 - v) / (y1 - y0) * ph

    parts = [
        f'<svg class="chart" viewBox="0 0 {W} {H}" role="img" '
        f'data-x0="{LEFT}" data-x1="{LEFT + pw}" data-t0="{t0}" data-t1="{t1}">'
    ]
    title = "Angles during the start" if lang == "en" else "Angles pendant le départ"
    parts.append(f"<title>{escape(title)}</title>")
    v = y0
    while v <= y1 + 1e-9:  # recessive horizontal grid + y labels
        parts.append(
            f'<line class="grid" x1="{LEFT}" x2="{LEFT + pw}" y1="{y(v):.1f}" y2="{y(v):.1f}"/>'
            f'<text class="tick" x="{LEFT - 6}" y="{y(v) + 4:.1f}" text-anchor="end">{v:g}°</text>'
        )
        v += Y_STEP
    step = 0.25 if t1 - t0 <= 3 else 0.5
    tick = math.ceil(t0 / step) * step
    while tick <= t1 + 1e-9:
        parts.append(
            f'<text class="tick" x="{x(tick):.1f}" y="{H - BOTTOM + 18}" '
            f'text-anchor="middle">{tick:.2f} s</text>'
        )
        tick += step
    last_x, row = -1e9, 0
    for t, label in markers(events, lang):
        if t0 <= t <= t1:
            row = 1 - row if x(t) - last_x < MIN_LABEL_GAP else 0  # stagger close labels
            last_x = x(t)
            parts.append(
                f'<line class="event" x1="{x(t):.1f}" x2="{x(t):.1f}" y1="{TOP}" '
                f'y2="{TOP + ph}"/><text class="event-label" x="{x(t):.1f}" '
                f'y="{TOP - 6 - 12 * row}" text-anchor="middle">{escape(label)}</text>'
            )
    for k, c in enumerate(curves, start=1):
        d, pen = [], "M"
        for t, val in zip(c.t, c.values, strict=True):
            if val is None:
                pen = "M"
                continue
            d.append(f"{pen}{x(t):.1f},{y(val):.1f}")
            pen = "L"
        parts.append(f'<path class="series s{k}" d="{" ".join(d)}"/>')
        points = [(t, val) for t, val in zip(c.t, c.values, strict=True) if val is not None]
        last = points[-1] if points else None
        if last is not None:  # direct label at the end of the line
            name = c.name_en if lang == "en" else c.name_fr
            parts.append(
                f'<text class="direct" x="{x(last[0]) + 6:.1f}" y="{y(last[1]) + 4:.1f}">'
                f"{escape(name)}</text>"
            )
    parts.append(
        f'<line class="crosshair" x1="0" x2="0" y1="{TOP}" y2="{TOP + ph}" visibility="hidden"/>'
    )
    parts.append("</svg>")
    return "".join(parts)


def chart_data(curves: list[Curve], lang: str) -> dict[str, object]:
    """Compact data for the page's crosshair tooltip."""
    return {
        "t": curves[0].t if curves else [],
        "series": [
            {"name": c.name_en if lang == "en" else c.name_fr, "values": c.values} for c in curves
        ],
    }
