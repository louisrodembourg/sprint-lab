import { useTranslation } from "react-i18next";

import { ApiError, type ClipStatus, type SessionRead } from "../api/client";
import { useSessions } from "../api/queries";
import { StatusBadge } from "../components/StatusBadge";

const ORDER: readonly ClipStatus[] = ["uploading", "queued", "running", "done", "failed"];

/** `YYYY-MM-DD` as a calendar day (no time zone shift). */
function formatDay(day: string, lang: string): string {
  const [y = 1970, m = 1, d = 1] = day.split("-").map(Number);
  return new Intl.DateTimeFormat(lang, { dateStyle: "full", timeZone: "UTC" }).format(
    new Date(Date.UTC(y, m - 1, d)),
  );
}

function SessionCard({ session }: { session: SessionRead }) {
  const { t, i18n } = useTranslation();
  const counts = ORDER.map((s) => [s, session.clips.filter((c) => c.status === s).length] as const);
  return (
    <li className="rounded-xl border border-stone-200 bg-white p-4 dark:border-stone-800 dark:bg-stone-900">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="font-medium first-letter:uppercase">{formatDay(session.day, i18n.language)}</h2>
        <span className="text-sm text-stone-500 dark:text-stone-400">
          {t("sessions.clips", { count: session.clips.length })}
        </span>
      </div>
      <p className="mt-1 text-sm text-stone-600 dark:text-stone-400">
        {session.place || t("sessions.noPlace")}
      </p>
      {session.clips.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-1.5">
          {counts
            .filter(([, n]) => n > 0)
            .map(([status, n]) => (
              <StatusBadge key={status} status={status} count={n} />
            ))}
        </div>
      )}
    </li>
  );
}

export function SessionsPage() {
  const { t } = useTranslation();
  const sessions = useSessions();

  return (
    <section aria-labelledby="sessions-title">
      <h1 id="sessions-title" className="text-2xl font-semibold tracking-tight">
        {t("sessions.title")}
      </h1>
      <div className="mt-6">
        {sessions.isPending ? (
          <p className="text-sm text-stone-500" aria-live="polite">
            {t("sessions.loading")}
          </p>
        ) : sessions.isError ? (
          <div
            role="alert"
            className="rounded-xl border border-track-100 bg-track-50 p-4 text-sm dark:border-track-700/40 dark:bg-track-700/10"
          >
            <p className="font-medium">{t("api.offline")}</p>
            <p className="mt-1 text-stone-600 dark:text-stone-400">
              {sessions.error instanceof ApiError && sessions.error.status < 500
                ? sessions.error.message
                : t("api.hint")}
            </p>
            <button
              type="button"
              onClick={() => void sessions.refetch()}
              className="mt-3 rounded-lg bg-stone-900 px-3 py-1.5 text-white dark:bg-stone-100 dark:text-stone-900"
            >
              {t("api.retry")}
            </button>
          </div>
        ) : sessions.data.length === 0 ? (
          <div className="rounded-xl border border-dashed border-stone-300 p-8 text-center dark:border-stone-700">
            <p className="font-medium">{t("sessions.empty")}</p>
            <p className="mt-1 text-sm text-stone-500 dark:text-stone-400">
              {t("sessions.emptyHint")}
            </p>
          </div>
        ) : (
          <ul className="grid gap-3 sm:grid-cols-2">
            {sessions.data.map((s) => (
              <SessionCard key={s.id} session={s} />
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
