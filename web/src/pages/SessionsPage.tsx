import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { isClientError, type ClipStatus, type SessionRead } from "../api/client";
import { useSessions } from "../api/queries";
import { NewSessionForm } from "../components/NewSessionForm";
import { StatusBadge } from "../components/StatusBadge";
import { formatDay } from "../format";

const ORDER: readonly ClipStatus[] = ["uploading", "queued", "running", "done", "failed"];

function SessionCard({ session }: { session: SessionRead }) {
  const { t, i18n } = useTranslation();
  const counts = ORDER.map((s) => [s, session.clips.filter((c) => c.status === s).length] as const);
  return (
    <li className="relative rounded-xl border border-stone-200 bg-white p-4 transition-colors hover:border-track-500 dark:border-stone-800 dark:bg-stone-900">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="font-medium first-letter:uppercase">
          {/* The whole card is the link (stretched over it). */}
          <Link to={`/sessions/${session.id}`} className="after:absolute after:inset-0">
            {formatDay(session.day, i18n.language)}
          </Link>
        </h2>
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

function LoadError({ error, retrying, onRetry }: {
  error: unknown;
  retrying: boolean;
  onRetry: () => void;
}) {
  const { t } = useTranslation();
  const refused = isClientError(error);
  return (
    <div
      role="alert"
      className="rounded-xl border border-track-100 bg-track-50 p-4 text-sm dark:border-track-700/40 dark:bg-track-700/10"
    >
      <p className="font-medium">{refused ? t("api.error") : t("api.offline")}</p>
      <p className="mt-1 text-stone-600 dark:text-stone-400">
        {refused ? error.message : t("api.hint")}
      </p>
      <button
        type="button"
        onClick={onRetry}
        disabled={retrying}
        className="mt-3 rounded-lg bg-stone-900 px-3 py-1.5 text-white disabled:opacity-60 dark:bg-stone-100 dark:text-stone-900"
      >
        {retrying ? t("api.retrying") : t("api.retry")}
      </button>
    </div>
  );
}

export function SessionsPage() {
  const { t } = useTranslation();
  const sessions = useSessions();
  const data = sessions.data;

  return (
    <section aria-labelledby="sessions-title">
      <h1 id="sessions-title" className="text-2xl font-semibold tracking-tight">
        {t("sessions.title")}
      </h1>
      <div className="mt-6 space-y-4">
        <NewSessionForm />
        {sessions.isError && (
          // A failed background refresh keeps the sessions already loaded below the alert.
          <LoadError
            error={sessions.error}
            retrying={sessions.isFetching}
            onRetry={() => void sessions.refetch()}
          />
        )}
        {data === undefined ? (
          sessions.isPending && (
            <p className="text-sm text-stone-500" aria-live="polite">
              {t("sessions.loading")}
            </p>
          )
        ) : data.length === 0 ? (
          <div className="rounded-xl border border-dashed border-stone-300 p-8 text-center dark:border-stone-700">
            <p className="font-medium">{t("sessions.empty")}</p>
            <p className="mt-1 text-sm text-stone-500 dark:text-stone-400">
              {t("sessions.emptyHint")}
            </p>
          </div>
        ) : (
          <ul className="grid gap-3 sm:grid-cols-2">
            {data.map((s) => (
              <SessionCard key={s.id} session={s} />
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
