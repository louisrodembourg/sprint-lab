import { type MouseEvent, useState } from "react";
import { useTranslation } from "react-i18next";

import type { Schemas, StartEvents } from "../../api/client";
import { frameAt } from "../../player/frames";
import { eventLabel } from "./eventLabels";
import { formatNumber } from "./format";

type Curve = Schemas["Curve"];

const W = 760;
const H = 280;
const M = { left: 44, right: 16, top: 30, bottom: 30 };
const PW = W - M.left - M.right;
const PH = H - M.top - M.bottom;
const Y_STEP = 30;
const SERIES = ["var(--series-1)", "var(--series-2)", "var(--series-3)"] as const;
/** Events drawn as vertical rules (touchdowns are numbered). */
const MARKED = new Set(["first_movement", "front_foot_off", "touchdown"]);

function niceRange(values: number[]): [number, number] {
  const lo = Math.floor(Math.min(...values) / Y_STEP) * Y_STEP;
  const hi = Math.ceil(Math.max(...values) / Y_STEP) * Y_STEP;
  return hi > lo ? [lo, hi] : [lo - Y_STEP, hi + Y_STEP];
}

/** SVG path of a curve, broken where a value is missing. */
function path(curve: Curve, x: (t: number) => number, y: (v: number) => number): string {
  let d = "";
  let pen = false;
  curve.values.forEach((v, i) => {
    const t = curve.t[i];
    if (v === null || t === undefined) {
      pen = false;
      return;
    }
    d += `${pen ? "L" : "M"}${x(t).toFixed(1)},${y(v).toFixed(1)}`;
    pen = true;
  });
  return d;
}

interface Props {
  curves: Curve[];
  events: StartEvents | null | undefined;
  time: number;
  onSeek: (time: number) => void;
}

/** Joint and segment angles against time, the video's current time as a cursor. */
export function CurvesChart({ curves, events, time, onSeek }: Props) {
  const { t, i18n } = useTranslation();
  const [hover, setHover] = useState<number | null>(null);
  const times = curves[0]?.t ?? [];
  const values = curves.flatMap((c) => c.values.filter((v): v is number => v !== null));
  if (times.length < 2 || values.length === 0) return null;

  const t0 = times[0] ?? 0;
  const t1 = times[times.length - 1] ?? 1;
  const [y0, y1] = niceRange(values);
  const x = (s: number) => M.left + ((s - t0) / (t1 - t0)) * PW;
  const y = (v: number) => M.top + (1 - (v - y0) / (y1 - y0)) * PH;
  const timeAt = (e: MouseEvent<SVGSVGElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    const sx = ((e.clientX - box.left) / box.width) * W;
    return t0 + ((sx - M.left) / PW) * (t1 - t0);
  };
  const lang = i18n.language === "en" ? "en" : "fr";
  const yTicks: number[] = [];
  for (let v = y0; v <= y1 + 1e-9; v += Y_STEP) yTicks.push(v);
  const xTicks: number[] = [];
  for (let s = Math.ceil(t0 * 2) / 2; s <= t1 + 1e-9; s += 0.5) xTicks.push(s);
  const marks = (events?.events ?? []).filter((e) => MARKED.has(e.name));
  const hi = hover === null ? null : frameAt(times, hover);

  return (
    <section aria-labelledby="curves-title">
      <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="curves-title" className="text-sm font-medium">
          {t("analysis.curves")}
        </h2>
        <ul className="flex flex-wrap gap-3 text-xs" aria-label={t("analysis.legend")}>
          {curves.map((c, k) => (
            <li key={c.curve_id} className="flex items-center gap-1.5">
              <span aria-hidden className="h-0.5 w-4 rounded" style={{ background: SERIES[k % 3] }} />
              {c[`name_${lang}`]}
            </li>
          ))}
        </ul>
      </div>
      <div className="relative">
        <svg
          viewBox={`0 0 ${String(W)} ${String(H)}`}
          role="img"
          aria-label={t("analysis.curves")}
          className="w-full cursor-crosshair select-none text-stone-500 dark:text-stone-400"
          onMouseMove={(e) => {
            setHover(timeAt(e));
          }}
          onMouseLeave={() => {
            setHover(null);
          }}
          onClick={(e) => {
            onSeek(Math.min(Math.max(timeAt(e), t0), t1));
          }}
        >
          {yTicks.map((v) => (
            <g key={v}>
              <line x1={M.left} x2={W - M.right} y1={y(v)} y2={y(v)} stroke="currentColor" strokeOpacity={0.15} />
              <text x={M.left - 6} y={y(v) + 4} textAnchor="end" fontSize={11} fill="currentColor">
                {formatNumber(v, 0, i18n.language)}°
              </text>
            </g>
          ))}
          {xTicks.map((s) => (
            <text key={s} x={x(s)} y={H - 10} textAnchor="middle" fontSize={11} fill="currentColor">
              {formatNumber(s, 1, i18n.language)} s
            </text>
          ))}
          {marks.map((e, k) => (
            <g key={`${e.name}-${String(e.frame)}`}>
              <line x1={x(e.t)} x2={x(e.t)} y1={M.top} y2={M.top + PH} stroke="currentColor" strokeOpacity={0.35} strokeDasharray="3 3" />
              <text x={x(e.t)} y={M.top - 8 - (k % 2) * 11} textAnchor="middle" fontSize={10} fill="currentColor">
                {e.name === "touchdown" ? t("events.touchdownShort", { step: e.step ?? "" }) : eventLabel(e, t)}
              </text>
            </g>
          ))}
          {curves.map((c, k) => (
            <path key={c.curve_id} d={path(c, x, y)} fill="none" stroke={SERIES[k % 3]} strokeWidth={2} strokeLinejoin="round" />
          ))}
          {time >= t0 && time <= t1 + 0.05 && (
            <line
              data-testid="curves-cursor"
              x1={x(Math.min(time, t1))}
              x2={x(Math.min(time, t1))}
              y1={M.top}
              y2={M.top + PH}
              className="stroke-track-600"
              strokeWidth={1.5}
            />
          )}
          {hi !== null && (
            <g>
              <line x1={x(times[hi] ?? 0)} x2={x(times[hi] ?? 0)} y1={M.top} y2={M.top + PH} stroke="currentColor" strokeOpacity={0.5} />
              {curves.map((c, k) => {
                const v = c.values[hi];
                return v === null || v === undefined ? null : (
                  <circle key={c.curve_id} cx={x(times[hi] ?? 0)} cy={y(v)} r={4} fill={SERIES[k % 3]} stroke="var(--color-white)" strokeWidth={2} />
                );
              })}
            </g>
          )}
        </svg>
        {hi !== null && (
          <div
            role="tooltip"
            className="pointer-events-none absolute top-2 rounded-md border border-stone-200 bg-white/95 px-2 py-1 text-xs shadow-sm dark:border-stone-700 dark:bg-stone-900/95"
            style={{ left: `${String((x(times[hi] ?? 0) / W) * 100)}%`, transform: "translateX(8px)" }}
          >
            <div className="font-mono tabular-nums">{formatNumber(times[hi] ?? 0, 3, i18n.language)} s</div>
            {curves.map((c) => {
              const v = c.values[hi];
              return (
                <div key={c.curve_id} className="flex justify-between gap-3">
                  <span>{c[`name_${lang}`]}</span>
                  <span className="font-mono tabular-nums">{v == null ? "–" : `${formatNumber(v, 1, i18n.language)}°`}</span>
                </div>
              );
            })}
          </div>
        )}
      </div>
      <p className="mt-1 text-xs text-stone-500 dark:text-stone-400">{t("analysis.curvesHint")}</p>
    </section>
  );
}
