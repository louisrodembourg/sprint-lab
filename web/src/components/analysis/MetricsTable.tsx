import { memo } from "react";
import { useTranslation } from "react-i18next";

import type { CatalogEntry, Report, Schemas } from "../../api/client";
import { formatNumber, formatValue } from "./format";

type Comparison = Schemas["Comparison"];
type MetricValue = Schemas["MetricValue"];

const PHASES = ["set", "block", "step_1", "step_2", "step_3", "step_4"] as const;

/** The athlete's value against the elite mean ± 1 SD band, with its own uncertainty. */
function EliteBand({ metric, comparison }: { metric: MetricValue; comparison: Comparison }) {
  const { mean, sd } = comparison.reference;
  const value = metric.value ?? mean;
  const u = metric.uncertainty ?? 0;
  const lo = Math.min(mean - 3 * sd, value - u);
  const hi = Math.max(mean + 3 * sd, value + u);
  const x = (v: number) => 4 + ((v - lo) / (hi - lo || 1)) * 152;
  return (
    <svg viewBox="0 0 160 20" className="h-5 w-40" aria-hidden>
      <line x1={4} x2={156} y1={10} y2={10} className="stroke-stone-300 dark:stroke-stone-700" />
      <rect
        x={x(mean - sd)}
        y={4}
        width={x(mean + sd) - x(mean - sd)}
        height={12}
        rx={3}
        className="fill-stone-200 dark:fill-stone-700"
      />
      <line x1={x(mean)} x2={x(mean)} y1={3} y2={17} className="stroke-stone-500" strokeWidth={1.5} />
      {u > 0 && (
        <line
          x1={x(value - u)}
          x2={x(value + u)}
          y1={10}
          y2={10}
          className={comparison.significant ? "stroke-track-600" : "stroke-stone-700 dark:stroke-stone-300"}
          strokeWidth={2}
        />
      )}
      <circle
        cx={x(value)}
        cy={10}
        r={4.5}
        className={
          (comparison.significant ? "fill-track-600" : "fill-stone-700 dark:fill-stone-300") +
          " stroke-white dark:stroke-stone-900"
        }
        strokeWidth={2}
      />
    </svg>
  );
}

interface Props {
  report: Report;
  catalog: CatalogEntry[];
}

/** Every measurement, by phase, with its elite reference when the literature gives one. */
export const MetricsTable = memo(function MetricsTable({ report, catalog }: Props) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language === "en" ? "en" : "fr";
  const entries = new Map(catalog.map((c) => [c.metric_id, c]));
  const comparisons = new Map((report.comparisons ?? []).map((c) => [c.metric.metric_id, c]));
  const metrics = (report.metrics ?? []).filter((m) => m.value !== null);
  const phaseOf = (m: MetricValue) => entries.get(m.metric_id)?.phase;
  const fmt = (v: number, unit: MetricValue["unit"]) => formatValue(v, unit, i18n.language, t);

  return (
    <section aria-labelledby="metrics-title">
      <h2 id="metrics-title" className="mb-2 text-sm font-medium">
        {t("analysis.metrics")}
      </h2>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[40rem] text-sm">
          <thead className="text-left text-xs text-stone-500 dark:text-stone-400">
            <tr>
              <th className="py-1.5 pr-3 font-medium">{t("analysis.metric")}</th>
              <th className="py-1.5 pr-3 text-right font-medium">{t("analysis.value")}</th>
              <th className="py-1.5 pr-3 text-right font-medium">{t("analysis.elite")}</th>
              <th className="py-1.5 font-medium">{t("analysis.position")}</th>
            </tr>
          </thead>
          {PHASES.map((phase) => {
            const rows = metrics.filter((m) => phaseOf(m) === phase);
            if (rows.length === 0) return null;
            return (
              <tbody key={phase} className="border-t border-stone-200 dark:border-stone-800">
                <tr>
                  <th colSpan={4} className="pt-3 pb-1 text-left text-xs font-semibold uppercase tracking-wide text-stone-500">
                    {t(`phases.${phase}`)}
                  </th>
                </tr>
                {rows.map((m) => {
                  const entry = entries.get(m.metric_id);
                  const c = comparisons.get(m.metric_id);
                  const value = m.value ?? 0;
                  return (
                    <tr key={`${m.metric_id}-${m.side ?? ""}`} className="align-middle">
                      <td className="py-1.5 pr-3">
                        <span title={entry?.definition}>{entry?.[`name_${lang}`] ?? m.metric_id}</span>
                        {m.side && (
                          <span className="ml-1 text-xs text-stone-500">({t(`sides.${m.side as "left"}`)})</span>
                        )}
                        {entry?.transferred && c && (
                          <span className="ml-1 text-xs text-stone-500">· {t("analysis.transferred")}</span>
                        )}
                        {entry?.from_video && c && (
                          <span className="ml-1 text-xs text-stone-500">· {t("analysis.fromVideo")}</span>
                        )}
                      </td>
                      <td className="py-1.5 pr-3 text-right font-mono tabular-nums whitespace-nowrap">
                        {fmt(value, m.unit)}
                        {m.uncertainty != null && m.uncertainty > 0 && (
                          <span className="text-stone-500"> ± {fmt(m.uncertainty, m.unit)}</span>
                        )}
                      </td>
                      <td className="py-1.5 pr-3 text-right font-mono tabular-nums whitespace-nowrap text-stone-600 dark:text-stone-400">
                        {c ? (
                          <>
                            {fmt(c.reference.mean, m.unit)} ± {fmt(c.reference.sd, m.unit)}{" "}
                            <span className="text-xs">(n={c.reference.n})</span>
                          </>
                        ) : (
                          <span className="font-sans text-xs">{t("analysis.noNorm")}</span>
                        )}
                      </td>
                      <td className="py-1.5">
                        {c && (
                          <span className="flex items-center gap-2">
                            <EliteBand metric={m} comparison={c} />
                            <span className="font-mono text-xs tabular-nums whitespace-nowrap">
                              z = {formatNumber(c.z, 1, i18n.language, true)}
                            </span>
                            {c.significant && (
                              <span className="sr-only">{t("analysis.significant")}</span>
                            )}
                          </span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            );
          })}
        </table>
      </div>
    </section>
  );
});
