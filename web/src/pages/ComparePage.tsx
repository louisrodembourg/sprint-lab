import { useCallback, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router";

import type { PoseTrack, Report, Schemas } from "../api/client";
import {
  useCatalog,
  useClip,
  useEliteClips,
  useEliteReport,
  useEliteTrack,
  useReport,
  useSessions,
  useTrack,
} from "../api/queries";
import { formatNumber } from "../components/analysis/format";
import { card, input, label } from "../components/ui";
import { DeltaTable } from "../compare/DeltaTable";
import { DualPlayer } from "../compare/DualPlayer";
import { anchorLabel } from "../compare/labels";
import { PhaseChart } from "../compare/PhaseChart";
import { anchorsOf, type ClipLike, commonAnchors, sharedAnchors } from "../compare/sync";
import { formatDay } from "../format";

type StartType = Schemas["ClipRead"]["start_type"];

/** A start to compare: one of the athlete's clips (`12`) or an elite library clip (`e:<id>`). */
interface Choice {
  value: string;
  label: string;
  group: "own" | "elite";
}

interface Side {
  /** the clip exists but is not analysed yet */
  pending: boolean;
  /** an elite clip that the library does not have (stale link) or cannot serve */
  missing: boolean;
  hasVideo: boolean;
  report?: Report;
  track?: PoseTrack;
  src: string;
  startType?: StartType;
  timeScale: number;
  postureOnly: boolean;
}

const ELITE = "e:";
const ELITE_ID = /^[a-z0-9-]+$/;

function useChoices(): Choice[] {
  const { t, i18n } = useTranslation();
  const sessions = useSessions();
  const elite = useEliteClips();
  const own = (sessions.data ?? []).flatMap((s) =>
    s.clips
      .filter((c) => c.status === "done")
      .map((c) => ({
        value: String(c.id),
        label: `${formatDay(s.day, i18n.language)} · ${c.filename} (#${String(c.id)})`,
        group: "own" as const,
      })),
  );
  const elites = (elite.data ?? []).map((c) => ({
    value: ELITE + c.clip_id,
    label: `${c.athlete} · ${c.clip_id}${c.usage === "posture_only" ? ` (${t("compare.postureShort")})` : ""}`,
    group: "elite" as const,
  }));
  return [...own, ...elites];
}

/** Both kinds of start behind one shape (hooks always called, enabled by the kind). */
function useSide(value: string | null): Side {
  const raw = value?.startsWith(ELITE) ? value.slice(ELITE.length) : undefined;
  const elite = raw === undefined ? undefined : ELITE_ID.test(raw) ? raw : "";
  const ownId = elite === undefined ? Number(value) : NaN;
  const own = Number.isInteger(ownId) && ownId > 0 ? ownId : undefined;

  const clip = useClip(own ?? 0, own !== undefined);
  const done = clip.data?.status === "done";
  const ownReport = useReport(own ?? 0, own !== undefined && done);
  const ownTrack = useTrack(own ?? 0, own !== undefined && done);
  const library = useEliteClips();
  const meta = library.data?.find((c) => c.clip_id === elite);
  const valid = elite !== undefined && elite !== "";
  const eliteReport = useEliteReport(elite ?? "", valid);
  const eliteTrack = useEliteTrack(elite ?? "", valid);

  if (elite !== undefined) {
    const known = library.data === undefined || meta !== undefined;
    return {
      pending: false,
      missing: !valid || !known || eliteReport.isError || eliteTrack.isError,
      hasVideo: meta?.has_video ?? false,
      report: eliteReport.data,
      track: eliteTrack.data,
      src: `/api/elite/${encodeURIComponent(elite)}/video`,
      startType: meta?.start_type,
      timeScale: eliteReport.data?.time_scale ?? meta?.time_scale ?? 1,
      postureOnly: meta?.usage === "posture_only",
    };
  }
  return {
    pending: own !== undefined && clip.data !== undefined && !done,
    missing: false,
    hasVideo: true,
    report: ownReport.data,
    track: ownTrack.data,
    src: `/api/clips/${String(own ?? 0)}/video`,
    startType: clip.data?.start_type,
    timeScale: 1,
    postureOnly: false,
  };
}

function useClipLike(id: string | null, report: Report | undefined, label: string) {
  return useMemo<ClipLike | undefined>(
    () =>
      report && id
        ? {
            id,
            label,
            anchors: anchorsOf(report.events),
            curves: report.curves ?? [],
          }
        : undefined,
    [id, report, label],
  );
}

export function ComparePage() {
  const { t, i18n } = useTranslation();
  const [params, setParams] = useSearchParams();
  const values = { a: params.get("a"), b: params.get("b") };
  const choices = useChoices();
  const a = useSide(values.a);
  const b = useSide(values.b);
  const catalog = useCatalog(a.startType ?? "blocks");
  const [time, setTime] = useState(0);
  const onTime = useCallback((s: number) => {
    setTime(s);
  }, []);

  const pick = (side: "a" | "b", value: string) => {
    const next = new URLSearchParams(params);
    if (value) next.set(side, value);
    else next.delete(side);
    setParams(next, { replace: true });
  };

  const labelOf = (value: string | null) => choices.find((c) => c.value === value)?.label ?? "";
  // Memoised: the page re-renders on every video frame (time cursor).
  const la = useClipLike(values.a, a.report, labelOf(values.a));
  const lb = useClipLike(values.b, b.report, labelOf(values.b));
  const pairs = useMemo(() => (la && lb ? commonAnchors(la.anchors, lb.anchors) : []), [la, lb]);
  const shared = useMemo(() => (la && lb ? sharedAnchors(la, lb) : undefined), [la, lb]);
  const sameNorms = a.startType !== undefined && a.startType === b.startType;
  const sides = { a, b };

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold tracking-tight">{t("compare.title")}</h1>
      <div className={card + " grid gap-3 sm:grid-cols-2"}>
        {(["a", "b"] as const).map((side) => (
          <label key={side} className={label}>
            {t("compare.pick", { side: side.toUpperCase() })}
            <select
              value={values[side] ?? ""}
              onChange={(e) => {
                pick(side, e.target.value);
              }}
              className={input + " mt-1"}
            >
              <option value="">{t("compare.choose")}</option>
              {(["own", "elite"] as const).map((group) => {
                const items = choices.filter((c) => c.group === group);
                return items.length === 0 ? null : (
                  <optgroup
                    key={group}
                    label={group === "own" ? t("compare.ownStarts") : t("compare.eliteClips")}
                  >
                    {items.map((c) => (
                      <option key={c.value} value={c.value}>
                        {c.label}
                      </option>
                    ))}
                  </optgroup>
                );
              })}
            </select>
          </label>
        ))}
        <p className="text-xs text-stone-500 sm:col-span-2 dark:text-stone-400">{t("compare.hint")}</p>
      </div>

      {(["a", "b"] as const).map((side) => {
        const s = sides[side];
        const name = side.toUpperCase();
        return (
          <div key={side} className="space-y-1">
            {s.missing && (
              <p role="alert" className="text-sm text-amber-700 dark:text-amber-400">
                {t("compare.eliteMissing", { side: name })}
              </p>
            )}
            {!s.missing && s.report && !s.hasVideo && (
              <p role="note" className="text-sm text-amber-700 dark:text-amber-400">
                {t("compare.noVideo", { side: name })}
              </p>
            )}
            {s.pending && (
              <p role="alert" className="text-sm text-amber-700 dark:text-amber-400">
                {t("compare.notReady", { side: name })}
              </p>
            )}
            {s.postureOnly && (
              <p role="note" className="text-sm text-amber-700 dark:text-amber-400">
                {t("compare.postureOnly", { side: name })}
              </p>
            )}
            {s.timeScale !== 1 && (
              <p className="text-sm text-stone-600 dark:text-stone-400">
                {t("compare.slowMotion", {
                  side: name,
                  factor: formatNumber(1 / s.timeScale, 0, i18n.language),
                })}
              </p>
            )}
          </div>
        );
      })}

      {la && lb && (
        <>
          <p className="text-sm text-stone-600 dark:text-stone-400">
            {pairs.length > 0
              ? t("compare.synced", {
                  count: pairs.length,
                  events: pairs.map((p) => anchorLabel(p.key, t)).join(", "),
                })
              : t("compare.unsynced")}
          </p>
          {a.track && b.track && a.hasVideo && b.hasVideo && (
            <DualPlayer
              key={`${values.a ?? ""}-${values.b ?? ""}`}
              a={{ src: a.src, track: a.track, label: la.label, timeScale: a.timeScale }}
              b={{ src: b.src, track: b.track, label: lb.label, timeScale: b.timeScale }}
              pairs={pairs}
              onTime={onTime}
              unknownClock={a.postureOnly || b.postureOnly}
            />
          )}
          <div className={card}>
            {shared && (
              <PhaseChart a={la} b={lb} anchors={shared} time={time * a.timeScale} />
            )}
          </div>
          {a.report && b.report && catalog.data && (
            <div className={card}>
              {!sameNorms && (
                <p className="mb-2 text-xs text-amber-700 dark:text-amber-400">{t("compare.mixedStarts")}</p>
              )}
              <DeltaTable
                a={a.report}
                b={b.report}
                catalog={catalog.data}
                sameNorms={sameNorms}
                anglesOnly={a.postureOnly || b.postureOnly}
              />
            </div>
          )}
        </>
      )}
    </div>
  );
}
