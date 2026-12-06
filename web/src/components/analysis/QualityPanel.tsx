import { memo } from "react";
import { useTranslation } from "react-i18next";

import type { Report, Schemas } from "../../api/client";
import { formatNumber } from "./format";

type Status = Schemas["Status"];

const DOT: Record<Status, string> = {
  ok: "bg-emerald-500",
  warn: "bg-amber-500",
  fail: "bg-track-600",
};

/** What the measurement rests on: video checks, fixed camera, pose model, keypoint noise. */
export const QualityPanel = memo(function QualityPanel({ report }: { report: Report }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language === "en" ? "en" : "fr";
  const model = typeof report.pose?.model === "string" ? report.pose.model : null;
  return (
    <section aria-labelledby="quality-title" className="space-y-3 text-sm">
      <h2 id="quality-title" className="text-sm font-medium">
        {t("analysis.quality")}
      </h2>
      {report.qc && (
        <div>
          <p className="text-xs font-medium text-stone-500 dark:text-stone-400">{t("analysis.qc")}</p>
          <ul className="mt-1 grid gap-x-4 gap-y-1 sm:grid-cols-2">
            {report.qc.checks.map((c) => (
              <li key={c.name} className="flex items-center gap-2" title={c.message}>
                <span aria-hidden className={"size-2 shrink-0 rounded-full " + DOT[c.status]} />
                <span>{t(`qcChecks.${c.name}`, { defaultValue: c.name })}</span>
                <span className="sr-only">{t(`qcStatus.${c.status}`)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      <ul className="space-y-1 text-stone-600 dark:text-stone-400">
        {report.camera && (
          <li>
            {t(report.camera.stabilised ? "analysis.cameraMoved" : "analysis.camera")}{" "}
            {t("analysis.cameraDrift", { drift: formatNumber(report.camera.drift_h * 100, 1, i18n.language) })}
            {report.camera.stabilised && (
              <>
                {" — "}
                {t("analysis.cameraStabilised", {
                  rotation: formatNumber(report.camera.rotation_deg, 1, i18n.language),
                })}
              </>
            )}
          </li>
        )}
        {report.noise_px != null && <li>{t("analysis.noise", { noise: formatNumber(report.noise_px, 1, i18n.language) })}</li>}
        {model && (
          <li>
            {t("analysis.pose")} <span className="font-mono text-xs">{model}</span>
          </li>
        )}
      </ul>
      {(report.reasons ?? []).length > 0 && (
        <div>
          <p className="text-xs font-medium text-stone-500 dark:text-stone-400">{t("analysis.caveats")}</p>
          <ul className="mt-1 list-disc pl-5">
            {(report.reasons ?? []).map((r, i) => (
              <li key={`${r.code}-${String(i)}`} title={r.detail || undefined}>
                {r[lang]}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
});
