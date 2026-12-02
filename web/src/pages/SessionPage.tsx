import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useParams } from "react-router";

import { isClientError, type SessionRead } from "../api/client";
import { useSessionProgress } from "../api/progress";
import { useDeleteSession, useSession } from "../api/queries";
import { ClipRow } from "../components/ClipRow";
import { ConfirmButton } from "../components/ConfirmButton";
import { SessionSummary } from "../components/SessionSummary";
import { card } from "../components/ui";
import { UploadZone } from "../components/UploadZone";
import { errorText } from "../errors";
import { formatDay } from "../format";
import { NotFoundPage } from "./NotFoundPage";

export function SessionPage() {
  const { sessionId } = useParams();
  const id = Number(sessionId);
  return Number.isInteger(id) && id > 0 ? <Session id={id} /> : <NotFoundPage />;
}

function Session({ id }: { id: number }) {
  const { t } = useTranslation();
  const session = useSession(id);

  if (session.data === undefined) {
    if (session.isPending) return <p className="text-sm text-stone-500">{t("session.loading")}</p>;
    const missing = isClientError(session.error) && session.error.status === 404;
    return (
      <div role="alert" className={card + " text-sm"}>
        <p>{missing ? t("session.notFound") : t("api.offline")}</p>
        <Link to="/" className="mt-2 inline-block text-track-700 underline dark:text-track-500">
          {t("session.back")}
        </Link>
      </div>
    );
  }

  return <SessionView key={session.data.id} session={session.data} />;
}

function SessionView({ session: s }: { session: SessionRead }) {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const remove = useDeleteSession();
  const [sending, setSending] = useState(false);
  useSessionProgress(s);
  const busy =
    sending || s.clips.some((c) => c.status === "uploading" || c.status === "running");
  return (
    <div className="space-y-6">
      <div>
        <Link to="/" className="text-sm text-stone-500 hover:underline dark:text-stone-400">
          ← {t("session.back")}
        </Link>
        <div className="mt-2 flex flex-wrap items-start justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight first-letter:uppercase">
              {formatDay(s.day, i18n.language)}
            </h1>
            <p className="mt-1 text-sm text-stone-600 dark:text-stone-400">
              {s.place || t("sessions.noPlace")}
            </p>
            {s.notes && <p className="mt-2 max-w-prose whitespace-pre-line text-sm">{s.notes}</p>}
          </div>
          <ConfirmButton
            label={t("session.delete")}
            confirm={t("session.confirmDelete")}
            disabled={busy || remove.isPending}
            title={busy ? t("session.busy") : undefined}
            onConfirm={() => {
              remove.mutate(s.id, { onSuccess: () => void navigate("/") });
            }}
          />
        </div>
        {remove.isError && (
          <p role="alert" className="mt-2 text-sm text-track-700 dark:text-track-500">
            {errorText(remove.error, t)}
          </p>
        )}
      </div>
      <UploadZone key={s.id} sessionId={s.id} onSendingChange={setSending} />
      <section aria-labelledby="clips-title" className={card}>
        <h2 id="clips-title" className="font-medium">
          {t("session.clips")}
        </h2>
        {s.clips.length === 0 ? (
          <p className="mt-2 text-sm text-stone-500 dark:text-stone-400">{t("session.noClips")}</p>
        ) : (
          <ul className="divide-y divide-stone-200 dark:divide-stone-800">
            {s.clips.map((c) => (
              <ClipRow key={c.id} clip={c} />
            ))}
          </ul>
        )}
      </section>
      <SessionSummary session={s} />
    </div>
  );
}
