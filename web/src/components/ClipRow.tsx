import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import type { ClipRead } from "../api/client";
import { useDeleteClip, useReport } from "../api/queries";
import { errorText } from "../errors";
import { ConfirmButton } from "./ConfirmButton";
import { StatusBadge } from "./StatusBadge";

const BUSY = new Set<ClipRead["status"]>(["uploading", "running"]);

function Step({ step }: { step: string }) {
  const { t, i18n } = useTranslation();
  const key = `steps.${step}`;
  // Steps come from the analysis pipeline; an unknown one is shown as sent.
  return <>{i18n.exists(key) ? t(key as "steps.starting") : step}</>;
}

function Reasons({ clip }: { clip: ClipRead }) {
  const { t, i18n } = useTranslation();
  const report = useReport(clip.id, clip.verdict === "inconclusive");
  const reasons = report.data?.reasons ?? [];
  if (reasons.length === 0) return null;
  const lang = i18n.language === "en" ? "en" : "fr";
  return (
    <div className="mt-2 text-sm">
      <p className="text-xs font-medium text-stone-500 dark:text-stone-400">{t("clip.reasons")}</p>
      <ul className="mt-1 list-disc space-y-0.5 pl-5">
        {reasons.map((r, i) => (
          <li key={`${r.code}-${String(i)}`} title={r.detail || undefined}>
            {r[lang]}
          </li>
        ))}
      </ul>
    </div>
  );
}

export function ClipRow({ clip }: { clip: ClipRead }) {
  const { t } = useTranslation();
  const remove = useDeleteClip(clip.session_id);

  return (
    <li className="py-3">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <span className="min-w-0 flex-1 truncate font-medium">{clip.filename}</span>
        <span className="text-xs text-stone-500 dark:text-stone-400">
          {t(`clip.startType.${clip.start_type}`)}
        </span>
        <StatusBadge status={clip.status} />
        <ConfirmButton
          label={t("clip.delete")}
          ariaLabel={t("clip.deleteLabel", { name: clip.filename })}
          confirm={t("session.confirmDelete")}
          disabled={BUSY.has(clip.status) || remove.isPending}
          onConfirm={() => {
            remove.mutate(clip.id);
          }}
        />
      </div>
      {(clip.status === "running" || clip.status === "queued") && clip.step !== "" && (
        <p className="mt-1 text-sm text-stone-600 dark:text-stone-400" aria-live="polite">
          <Step step={clip.step} />…
        </p>
      )}
      {clip.status === "failed" && (
        <p className="mt-1 text-sm text-track-700 dark:text-track-500">
          {t("clip.failed", { error: clip.error ?? "" })}
        </p>
      )}
      {clip.status === "done" && (
        <p
          className={
            "mt-1 text-sm font-medium " +
            (clip.verdict === "ok"
              ? "text-emerald-700 dark:text-emerald-400"
              : "text-amber-700 dark:text-amber-400")
          }
        >
          {clip.verdict === "ok" ? t("clip.ok") : t("clip.inconclusive")}
          {" · "}
          <Link to={`/clips/${String(clip.id)}`} className="font-normal underline">
            {t("analysis.open")}
          </Link>
        </p>
      )}
      {clip.status === "done" && <Reasons clip={clip} />}
      {remove.isError && (
        <p role="alert" className="mt-1 text-sm text-track-700 dark:text-track-500">
          {errorText(remove.error, t)}
        </p>
      )}
    </li>
  );
}
