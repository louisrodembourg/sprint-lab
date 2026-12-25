import { memo } from "react";
import { useTranslation } from "react-i18next";

import type { CatalogEntry, Schemas } from "../../api/client";
import { formatNumber, formatValue } from "./format";

type Advice = Schemas["Advice"];

/** Cards shown first; the others are folded below (the HTML report shows more, for print). */
export const TOP_CARDS = 3;

function AdviceCard({ advice: a, name }: { advice: Advice; name: string }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language === "en" ? "en" : "fr";
  const fmt = (v: number) => formatValue(v, a.unit as "deg", i18n.language, t);
  const num = (v: number, d = 2) => formatNumber(v, d, i18n.language);
  const borrowed = a.transfer_weight !== 1;
  return (
    <article className="rounded-xl border border-stone-200 bg-white p-4 dark:border-stone-800 dark:bg-stone-900">
      <header className="flex items-start gap-3">
        <span className="grid size-7 shrink-0 place-items-center rounded-full bg-track-600 text-sm font-semibold text-white">
          {a.rank}
        </span>
        <div className="min-w-0">
          <h3 className="font-medium">
            {name}
            {a.side && <span className="ml-1 text-sm text-stone-500">({t(`sides.${a.side as "left"}`)})</span>}
          </h3>
          <p className="font-mono text-xs tabular-nums text-stone-600 dark:text-stone-400">
            {t("analysis.youVsElite", { value: fmt(a.value), mean: fmt(a.elite_mean), sd: fmt(a.elite_sd) })}{" "}
            · z = {formatNumber(a.z, 1, i18n.language, true)} · {t("analysis.confidence", { percent: Math.round(a.confidence * 100) })}
          </p>
          {borrowed && (
            <p className="mt-1 text-xs text-amber-700 dark:text-amber-400">{t("analysis.transferred")}</p>
          )}
        </div>
      </header>
      <p className="mt-3 text-sm">{a.cue[`cue_${lang}`]}</p>
      <p className="mt-2 text-sm text-stone-600 dark:text-stone-400">
        <span className="font-medium text-stone-800 dark:text-stone-200">{t("analysis.drill")} </span>
        {a.cue[`drill_${lang}`]}
      </p>
      <details className="mt-3 text-sm">
        <summary className="cursor-pointer text-xs font-medium text-stone-500 dark:text-stone-400">
          {t("analysis.calculation")}
        </summary>
        <p className="mt-2 font-mono text-xs tabular-nums">
          {t("analysis.priorityFormula")}
          {borrowed && ` × ${t("analysis.transferTerm")}`} = {num(a.z_capped)} × {num(a.importance)} × {num(a.confidence)}
          {borrowed && ` × ${num(a.transfer_weight)}`} ={" "}
          <strong>{num(a.priority, 3)}</strong>
        </p>
        <p className="mt-2 text-xs font-medium">{t("analysis.why")}</p>
        <p className="text-xs text-stone-600 dark:text-stone-400">{a.why}</p>
        <p className="mt-2 text-xs font-medium">{t("analysis.sources")}</p>
        <ul className="list-disc pl-5 text-xs text-stone-600 dark:text-stone-400">
          {a.sources.map((s) => (
            <li key={s}>{s}</li>
          ))}
          <li>
            {lang === "fr" ? a.cue_source_fr : a.cue_source} ({t("analysis.evidence", { level: a.cue_evidence_level })})
          </li>
        </ul>
      </details>
    </article>
  );
}

export const AdviceCards = memo(function AdviceCards({
  advice,
  catalog,
}: {
  advice: Advice[];
  catalog: CatalogEntry[];
}) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language === "en" ? "en" : "fr";
  const names = new Map(catalog.map((c) => [c.metric_id, c[`name_${lang}`]]));
  const name = (a: Advice) => names.get(a.metric_id) ?? a.metric_id;
  const top = advice.slice(0, TOP_CARDS);
  const rest = advice.slice(TOP_CARDS);
  return (
    <section aria-labelledby="advice-title">
      <h2 id="advice-title" className="mb-2 text-sm font-medium">
        {t("analysis.advice")}
      </h2>
      {advice.length === 0 ? (
        <p className="text-sm text-stone-600 dark:text-stone-400">{t("analysis.noAdvice")}</p>
      ) : (
        <div className="grid gap-3 lg:grid-cols-3">
          {top.map((a) => (
            <AdviceCard key={`${a.metric_id}-${a.side ?? ""}`} advice={a} name={name(a)} />
          ))}
        </div>
      )}
      {rest.length > 0 && (
        <details className="mt-3 text-sm">
          <summary className="cursor-pointer text-stone-600 dark:text-stone-400">
            {t("analysis.otherAdvice", { count: rest.length })}
          </summary>
          <div className="mt-3 grid gap-3 lg:grid-cols-3">
            {rest.map((a) => (
              <AdviceCard key={`${a.metric_id}-${a.side ?? ""}`} advice={a} name={name(a)} />
            ))}
          </div>
        </details>
      )}
    </section>
  );
});
