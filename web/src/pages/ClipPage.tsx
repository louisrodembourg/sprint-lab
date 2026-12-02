import { useCallback, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router";

import { type ClipRead, isClientError } from "../api/client";
import { useCatalog, useClip, useReport, useTrack } from "../api/queries";
import { AdviceCards } from "../components/analysis/AdviceCards";
import { nextDistance, type Point } from "../components/analysis/calibration";
import { CalibrationPanel } from "../components/analysis/CalibrationPanel";
import { CurvesChart } from "../components/analysis/CurvesChart";
import { MetricsTable } from "../components/analysis/MetricsTable";
import { QualityPanel } from "../components/analysis/QualityPanel";
import { Timeline } from "../components/analysis/Timeline";
import { VideoPlayer } from "../components/analysis/VideoPlayer";
import { card } from "../components/ui";
import { errorText } from "../errors";
import { frameAt, seekTime } from "../player/frames";
import { NotFoundPage } from "./NotFoundPage";

export function ClipPage() {
  const { clipId } = useParams();
  const id = Number(clipId);
  return Number.isInteger(id) && id > 0 ? <Analysis id={id} /> : <NotFoundPage />;
}

function Problem({ children, sessionId }: { children: string; sessionId?: number }) {
  const { t } = useTranslation();
  return (
    <div role="alert" className={card + " text-sm"}>
      <p>{children}</p>
      <Link
        to={sessionId === undefined ? "/" : `/sessions/${String(sessionId)}`}
        className="mt-2 inline-block text-track-700 underline dark:text-track-500"
      >
        {sessionId === undefined ? t("session.back") : t("analysis.back")}
      </Link>
    </div>
  );
}

function Analysis({ id }: { id: number }) {
  const { t } = useTranslation();
  const clip = useClip(id);
  if (clip.data === undefined) {
    if (clip.isPending) return <p className="text-sm text-stone-500">{t("analysis.loading")}</p>;
    const missing = isClientError(clip.error) && clip.error.status === 404;
    return <Problem>{missing ? t("analysis.notFound") : errorText(clip.error, t)}</Problem>;
  }
  if (clip.data.status === "failed") {
    return (
      <Problem sessionId={clip.data.session_id}>
        {t("analysis.failed", { error: clip.data.error ?? "" })}
      </Problem>
    );
  }
  if (clip.data.status !== "done") {
    return <Problem sessionId={clip.data.session_id}>{t("analysis.notReady")}</Problem>;
  }
  return <Done clip={clip.data} />;
}

function Done({ clip }: { clip: ClipRead }) {
  const { t, i18n } = useTranslation();
  const report = useReport(clip.id, true);
  const track = useTrack(clip.id, true);
  const catalog = useCatalog(clip.start_type);
  const videoRef = useRef<HTMLVideoElement>(null);
  const [time, setTime] = useState(0);
  const [points, setPoints] = useState<Point[] | null>(null);
  const onTime = useCallback((s: number) => {
    setTime(s);
  }, []);

  const times = track.data?.t;
  const seek = useCallback(
    (s: number) => {
      const video = videoRef.current;
      if (video === null) return;
      video.pause();
      // Land inside the frame on screen at `s` (event times are sub-frame).
      video.currentTime = times ? seekTime(times, frameAt(times, s)) : s;
    },
    [times],
  );

  if (report.data === undefined) {
    if (report.isPending) return <p className="text-sm text-stone-500">{t("analysis.loading")}</p>;
    return <Problem sessionId={clip.session_id}>{errorText(report.error, t)}</Problem>;
  }
  const r = report.data;
  const entries = catalog.data;
  const lang = i18n.language === "en" ? "en" : "fr";
  const duration = times?.at(-1) ?? r.qc?.probe.duration_s ?? 1;
  const ok = r.verdict === "ok";

  return (
    <div className="space-y-8">
      <div>
        <Link
          to={`/sessions/${String(clip.session_id)}`}
          className="text-sm text-stone-500 hover:underline dark:text-stone-400"
        >
          ← {t("analysis.back")}
        </Link>
        <div className="mt-2 flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <h1 className="text-2xl font-semibold tracking-tight">{clip.filename}</h1>
          <span className="text-sm text-stone-500">{t(`clip.startType.${clip.start_type}`)}</span>
          <span
            className={
              "rounded-full px-2 py-0.5 text-xs font-medium " +
              (ok
                ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300"
                : "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300")
            }
          >
            {ok ? t("clip.ok") : t("clip.inconclusive")}
          </span>
          <Link
            to={`/compare?a=${String(clip.id)}`}
            className="ml-auto text-sm text-track-700 underline dark:text-track-500"
          >
            {t("compare.open")}
          </Link>
        </div>
        {(r.reasons ?? []).some((reason) => reason.code === "synthetic_pose") && (
          <p role="note" className="mt-2 rounded-lg bg-amber-100 px-3 py-2 text-sm text-amber-900 dark:bg-amber-950 dark:text-amber-200">
            {(r.reasons ?? []).find((reason) => reason.code === "synthetic_pose")?.[lang]}
          </p>
        )}
        {!ok && (r.reasons ?? []).length > 0 && (
          <ul className="mt-2 list-disc pl-5 text-sm text-amber-800 dark:text-amber-300">
            {(r.reasons ?? []).map((reason, i) => (
              <li key={`${reason.code}-${String(i)}`}>{reason[lang]}</li>
            ))}
          </ul>
        )}
      </div>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <div className="space-y-4">
          {track.isPending ? (
            // Wait for the keypoints: one video element, not a plain one swapped for the player.
            <div className="aspect-video animate-pulse rounded-xl bg-stone-200 dark:bg-stone-800" />
          ) : track.data ? (
            <VideoPlayer
              src={`/api/clips/${String(clip.id)}/video`}
              track={track.data}
              videoRef={videoRef}
              onTime={onTime}
              pick={
                points === null
                  ? undefined
                  : {
                      marks: points.map((p, i) => ({ x: p.x, y: p.y, label: String(i + 1) })),
                      onPick: (x, y) => {
                        setPoints([...points, { x, y, distance: nextDistance(points) }]);
                      },
                    }
              }
            />
          ) : (
            <>
              <video
                ref={videoRef}
                src={`/api/clips/${String(clip.id)}/video`}
                controls
                muted
                playsInline
                aria-label={t("analysis.video")}
                onTimeUpdate={(e) => {
                  onTime(e.currentTarget.currentTime);
                }}
                onSeeked={(e) => {
                  onTime(e.currentTarget.currentTime);
                }}
                className="w-full rounded-xl bg-black"
              />
              <p className="text-xs text-stone-500 dark:text-stone-400">{t("analysis.noSkeleton")}</p>
            </>
          )}
          {r.events && !track.isPending && <Timeline events={r.events} duration={duration} time={time} onSeek={seek} />}
          {track.data && (
            <CalibrationPanel
              sessionId={clip.session_id}
              report={r}
              points={points}
              onPoints={setPoints}
            />
          )}
        </div>
        <div className={card}>
          <QualityPanel report={r} />
        </div>
      </div>

      {(r.curves ?? []).length > 0 && (
        <div className={card}>
          <CurvesChart curves={r.curves ?? []} events={r.events} time={time} onSeek={seek} />
        </div>
      )}
      {catalog.isError && (
        <p role="alert" className="text-sm text-track-700 dark:text-track-500">
          {t("analysis.catalogError")}
        </p>
      )}
      {entries && ok && <AdviceCards advice={r.advice ?? []} catalog={entries} />}
      {entries && (r.metrics ?? []).length > 0 && (
        <div className={card}>
          <MetricsTable report={r} catalog={entries} />
        </div>
      )}
    </div>
  );
}
