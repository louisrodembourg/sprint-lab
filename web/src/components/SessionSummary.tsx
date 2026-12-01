import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import type { Schemas, SessionRead } from "../api/client";
import { useCatalog, useSessionSummary } from "../api/queries";
import { formatNumber, formatValue } from "./analysis/format";
import { card } from "./ui";

type Summary = Schemas["StartTypeSummary"];

/** Mean, own variability (SD = SEM) and the minimal real change of each metric (Weir 2005). */
export function SessionSummary({ session }: { session: SessionRead }) {
  const { t } = useTranslation();
  const summary = useSessionSummary(session);
  if (!summary.data || summary.data.length === 0) return null;
  const names = new Map(session.clips.map((c) => [String(c.id), c.filename]));
  return (
    <section aria-labelledby="summary-title" className={card + " space-y-4"}>
      <div>
        <h2 id="summary-title" className="font-medium">
          {t("summary.title")}
        </h2>
        <p className="mt-1 text-xs text-stone-500 dark:text-stone-400">{t("summary.hint")}</p>
      </div>
      {summary.data.map((s) => (
        <StartTypeBlock key={s.start_type} summary={s} names={names} />
      ))}
    </section>
  );
}

function StartTypeBlock({ summary: s, names }: { summary: Summary; names: Map<string, string> }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language === "en" ? "en" : "fr";
  const catalog = useCatalog(s.start_type);
  const metricName = new Map((catalog.data ?? []).map((c) => [c.metric_id, c[`name_${lang}`]]));
  const order = new Map((catalog.data ?? []).map((c, i) => [c.metric_id, i]));
  const metrics = [...s.metrics].sort(
    (p, q) => (order.get(p.metric_id) ?? 99) - (order.get(q.metric_id) ?? 99),
  );
  type Unit = Summary["metrics"][number]["unit"];
  const fmt = (v: number, unit: Unit) => formatValue(v, unit, i18n.language, t);
  // A slope is small: signed, 2 significant digits ("+0,0004 s"), never rounded to zero.
  const slope = (v: number, unit: Unit) => {
    const n = new Intl.NumberFormat(i18n.language, {
      maximumSignificantDigits: 2,
      signDisplay: "exceptZero",
    }).format(v);
    const symbol = t(`units.${unit as "deg"}`);
    return unit === "deg" || symbol === "" ? `${n}${symbol}` : `${n} ${symbol}`;
  };
  return (
    <div className="space-y-2">
      <h3 className="text-sm font-medium">
        {t(`upload.startTypes.${s.start_type}`)} ·{" "}
        {t("summary.starts", { count: s.starts.length })}
        {s.left_out.length > 0 && ` · ${t("summary.leftOut", { count: s.left_out.length })}`}
      </h3>
      {s.metrics.length === 0 ? (
        <p className="text-sm text-amber-700 dark:text-amber-400">
          {s.starts.length < 3 ? t("summary.tooFew") : t("summary.noMetric")}
        </p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-xs text-stone-500 dark:text-stone-400">
              <tr>
                <th className="py-1 pr-3 font-normal">{t("summary.metric")}</th>
                <th className="py-1 pr-3 font-normal">{t("summary.mean")}</th>
                <th className="py-1 pr-3 font-normal">{t("summary.sd")}</th>
                <th className="py-1 pr-3 font-normal">{t("summary.cv")}</th>
                <th className="py-1 pr-3 font-normal">{t("summary.minimalChange")}</th>
                <th className="py-1 font-normal">{t("summary.trend")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-stone-200 dark:divide-stone-800">
              {metrics.map((m) => (
                <tr key={m.metric_id}>
                  <td className="py-1 pr-3">
                    {metricName.get(m.metric_id) ?? m.metric_id}
                    <span className="ml-1 text-xs text-stone-500">({m.n})</span>
                  </td>
                  <td className="py-1 pr-3 tabular-nums">{fmt(m.mean, m.unit)}</td>
                  <td className="py-1 pr-3 tabular-nums">{fmt(m.sd, m.unit)}</td>
                  <td className="py-1 pr-3 tabular-nums">
                    {m.cv == null ? "–" : `${formatNumber(m.cv * 100, 1, i18n.language)} %`}
                  </td>
                  <td className="py-1 pr-3 tabular-nums">{fmt(m.minimal_difference, m.unit)}</td>
                  <td className="py-1">
                    {m.trend ? (
                      <span className="text-amber-700 dark:text-amber-400">
                        {t("summary.trendFound", {
                          slope: slope(m.trend_per_start, m.unit),
                        })}
                      </span>
                    ) : (
                      <span className="text-stone-500">{t("summary.noTrend")}</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {s.typical_start && (
        <p className="text-sm">
          {t("summary.typical", { name: names.get(s.typical_start) ?? `#${s.typical_start}` })}{" "}
          <Link
            to={`/compare?a=${s.typical_start}`}
            className="text-track-700 underline dark:text-track-500"
          >
            {t("summary.compareTypical")}
          </Link>
        </p>
      )}
    </div>
  );
}
