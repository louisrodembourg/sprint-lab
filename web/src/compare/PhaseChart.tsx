import { useState } from "react";
import { useTranslation } from "react-i18next";

import { formatNumber } from "../components/analysis/format";
import { Segmented } from "../components/Segmented";
import { anchorLabel } from "./labels";
import { type Anchor, type ClipLike, normalise, phaseOf } from "./sync";

const W = 760;
const H = 260;
const M = { left: 44, right: 16, top: 16, bottom: 34 };
const PW = W - M.left - M.right;
const PH = H - M.top - M.bottom;
const COLORS = { a: "var(--series-1)", b: "var(--series-2)" } as const;

interface Props {
  a: ClipLike;
  b: ClipLike;
  anchors: { a: Anchor[]; b: Anchor[] };
  /** A's current time in REAL seconds (video time × A's time scale): the events' clock. */
  time: number;
}

/** One angle of both starts on a shared phase axis: event k at x = k for both. */
export function PhaseChart({ a, b, anchors, time }: Props) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language === "en" ? "en" : "fr";
  const ids = a.curves.map((c) => c.curve_id).filter((id) => b.curves.some((c) => c.curve_id === id));
  const [chosen, setChosen] = useState<string | undefined>(undefined);
  const id = chosen !== undefined && ids.includes(chosen) ? chosen : ids[0];
  const ca = a.curves.find((c) => c.curve_id === id);
  const cb = b.curves.find((c) => c.curve_id === id);
  const k = anchors.a.length - 1;
  if (ca === undefined || cb === undefined || k < 1) return null;

  const pa = normalise(ca, anchors.a);
  const pb = normalise(cb, anchors.b);
  const all = [...pa, ...pb].map((p) => p.v);
  if (all.length === 0) return null;
  const y0 = Math.floor(Math.min(...all) / 30) * 30;
  const y1 = Math.max(Math.ceil(Math.max(...all) / 30) * 30, y0 + 30);
  const x = (p: number) => M.left + (p / k) * PW;
  const y = (v: number) => M.top + (1 - (v - y0) / (y1 - y0)) * PH;
  const line = (pts: { x: number; v: number }[]) =>
    pts.map((p, i) => `${i ? "L" : "M"}${x(p.x).toFixed(1)},${y(p.v).toFixed(1)}`).join("");
  const ticks: number[] = [];
  for (let v = y0; v <= y1; v += 30) ticks.push(v);
  const cursor = phaseOf(anchors.a, time);

  return (
    <section aria-labelledby="phase-title">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h2 id="phase-title" className="text-sm font-medium">
          {t("compare.curves")}
        </h2>
        <Segmented
          label={t("compare.curves")}
          value={id ?? ""}
          options={ids.map((cid) => ({
            value: cid,
            label: a.curves.find((c) => c.curve_id === cid)?.[`name_${lang}`] ?? cid,
          }))}
          onChange={setChosen}
        />
      </div>
      <ul className="mb-1 flex gap-4 text-xs" aria-label={t("analysis.legend")}>
        {(["a", "b"] as const).map((side) => (
          <li key={side} className="flex items-center gap-1.5">
            <span aria-hidden className="h-0.5 w-4 rounded" style={{ background: COLORS[side] }} />
            {side.toUpperCase()} · {(side === "a" ? a : b).label}
          </li>
        ))}
      </ul>
      <svg
        viewBox={`0 0 ${String(W)} ${String(H)}`}
        role="img"
        aria-label={t("compare.curves")}
        className="w-full text-stone-500 dark:text-stone-400"
      >
        {ticks.map((v) => (
          <g key={v}>
            <line x1={M.left} x2={W - M.right} y1={y(v)} y2={y(v)} stroke="currentColor" strokeOpacity={0.15} />
            <text x={M.left - 6} y={y(v) + 4} textAnchor="end" fontSize={11} fill="currentColor">
              {formatNumber(v, 0, i18n.language)}°
            </text>
          </g>
        ))}
        {anchors.a.map((anchor, i) => (
          <g key={anchor.key}>
            <line x1={x(i)} x2={x(i)} y1={M.top} y2={M.top + PH} stroke="currentColor" strokeOpacity={0.3} strokeDasharray="3 3" />
            <text x={x(i)} y={H - 12 - (i % 2) * 11} textAnchor="middle" fontSize={10} fill="currentColor">
              {anchorLabel(anchor.key, t)}
            </text>
          </g>
        ))}
        <path d={line(pa)} fill="none" stroke={COLORS.a} strokeWidth={2} />
        <path d={line(pb)} fill="none" stroke={COLORS.b} strokeWidth={2} />
        {cursor !== undefined && (
          <line x1={x(cursor)} x2={x(cursor)} y1={M.top} y2={M.top + PH} className="stroke-track-600" strokeWidth={1.5} data-testid="phase-cursor" />
        )}
      </svg>
      <p className="mt-1 text-xs text-stone-500 dark:text-stone-400">{t("compare.curvesHint")}</p>
    </section>
  );
}
