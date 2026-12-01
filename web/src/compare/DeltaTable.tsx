import { useTranslation } from "react-i18next";

import type { CatalogEntry, Report } from "../api/client";
import { formatValue } from "../components/analysis/format";

interface Props {
  a: Report;
  b: Report;
  catalog: CatalogEntry[];
  /** Both starts are compared with the same norms (same start type): "closer" is meaningful. */
  sameNorms: boolean;
  /** A clip is posture-only (elite, capture rate or camera unverified): angles only. */
  anglesOnly?: boolean;
}

/** Measurements of both starts, B − A, and which one is closer to the elite mean (by |z|). */
export function DeltaTable({ a, b, catalog, sameNorms, anglesOnly = false }: Props) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language === "en" ? "en" : "fr";
  const names = new Map(catalog.map((c) => [c.metric_id, c[`name_${lang}`]]));
  const key = (m: { metric_id: string; side?: string | null }) => `${m.metric_id}|${m.side ?? ""}`;
  const inB = new Map((b.metrics ?? []).filter((m) => m.value !== null).map((m) => [key(m), m]));
  // One comparison per measured metric (and side): compare_all aggregates the norms of a metric.
  const zA = new Map((a.comparisons ?? []).map((c) => [key(c.metric), c.z]));
  const zB = new Map((b.comparisons ?? []).map((c) => [key(c.metric), c.z]));
  const order = new Map(catalog.map((c, i) => [c.metric_id, i]));
  const rows = (a.metrics ?? [])
    .filter((m) => m.value !== null && inB.has(key(m)) && !(anglesOnly && m.unit !== "deg"))
    .sort((p, q) => (order.get(p.metric_id) ?? 99) - (order.get(q.metric_id) ?? 99));
  const fmt = (v: number, unit: (typeof rows)[number]["unit"]) => formatValue(v, unit, i18n.language, t);

  return (
    <section aria-labelledby="delta-title">
      <h2 id="delta-title" className="mb-2 text-sm font-medium">
        {t("compare.metrics")}
      </h2>
      {rows.length === 0 ? (
        <p className="text-sm text-stone-500">{t("compare.noShared")}</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[36rem] text-sm">
            <thead className="text-left text-xs text-stone-500 dark:text-stone-400">
              <tr>
                <th className="py-1.5 pr-3 font-medium">{t("analysis.metric")}</th>
                <th className="py-1.5 pr-3 text-right font-medium">A</th>
                <th className="py-1.5 pr-3 text-right font-medium">B</th>
                <th className="py-1.5 pr-3 text-right font-medium">{t("compare.delta")}</th>
                <th className="py-1.5 font-medium">{t("compare.closer")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-stone-100 dark:divide-stone-800">
              {rows.map((m) => {
                const other = inB.get(key(m));
                if (other?.value == null || m.value === null) return null;
                const delta = other.value - m.value;
                const za = zA.get(key(m));
                const zb = zB.get(key(m));
                const closer =
                  !sameNorms || za === undefined || zb === undefined
                    ? null
                    : Math.abs(Math.abs(za) - Math.abs(zb)) < 0.1
                      ? t("compare.same")
                      : Math.abs(zb) < Math.abs(za)
                        ? "B"
                        : "A";
                return (
                  <tr key={key(m)}>
                    <td className="py-1.5 pr-3">
                      {names.get(m.metric_id) ?? m.metric_id}
                      {m.side && <span className="ml-1 text-xs text-stone-500">({t(`sides.${m.side as "left"}`)})</span>}
                    </td>
                    <td className="py-1.5 pr-3 text-right font-mono tabular-nums">{fmt(m.value, m.unit)}</td>
                    <td className="py-1.5 pr-3 text-right font-mono tabular-nums">{fmt(other.value, m.unit)}</td>
                    <td className="py-1.5 pr-3 text-right font-mono tabular-nums">
                      {formatValue(delta, m.unit, i18n.language, t, true)}
                    </td>
                    <td className="py-1.5 text-xs">{closer ?? "–"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
