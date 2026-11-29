import { useCallback, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router";

import type { ClipRead, Report } from "../api/client";
import { useCatalog, useClip, useReport, useSessions, useTrack } from "../api/queries";
import { card, input, label } from "../components/ui";
import { DeltaTable } from "../compare/DeltaTable";
import { DualPlayer } from "../compare/DualPlayer";
import { anchorLabel } from "../compare/labels";
import { PhaseChart } from "../compare/PhaseChart";
import { anchorsOf, type ClipLike, commonAnchors, sharedAnchors } from "../compare/sync";
import { formatDay } from "../format";

function useBundle(id: number | undefined) {
  const valid = id !== undefined;
  const clip = useClip(id ?? 0, valid);
  const done = clip.data?.status === "done";
  const report = useReport(id ?? 0, valid && done);
  const track = useTrack(id ?? 0, valid && done);
  return { clip: clip.data, report: report.data, track: track.data, done };
}

function parseId(value: string | null): number | undefined {
  const n = Number(value);
  return Number.isInteger(n) && n > 0 ? n : undefined;
}

/** Every analysed clip, newest session first, for the two pickers. */
function useDoneClips(): { clip: ClipRead; label: string }[] {
  const { i18n } = useTranslation();
  const sessions = useSessions();
  return (sessions.data ?? []).flatMap((s) =>
    s.clips
      .filter((c) => c.status === "done")
      .map((c) => ({ clip: c, label: `${formatDay(s.day, i18n.language)} · ${c.filename} (#${String(c.id)})` })),
  );
}

function useClipLike(
  id: number | undefined,
  report: Report | undefined,
  choices: { clip: ClipRead; label: string }[],
): ClipLike | undefined {
  const label = choices.find((c) => c.clip.id === id)?.label ?? "";
  return useMemo(
    () =>
      report && id !== undefined
        ? { id: String(id), label, anchors: anchorsOf(report.events), curves: report.curves ?? [] }
        : undefined,
    [id, report, label],
  );
}

export function ComparePage() {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const ids = { a: parseId(params.get("a")), b: parseId(params.get("b")) };
  const choices = useDoneClips();
  const a = useBundle(ids.a);
  const b = useBundle(ids.b);
  const catalog = useCatalog(a.clip?.start_type ?? "blocks");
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

  // Memoised: the page re-renders on every video frame (time cursor).
  const la = useClipLike(ids.a, a.report, choices);
  const lb = useClipLike(ids.b, b.report, choices);
  const pairs = useMemo(() => (la && lb ? commonAnchors(la.anchors, lb.anchors) : []), [la, lb]);
  const shared = useMemo(() => (la && lb ? sharedAnchors(la, lb) : undefined), [la, lb]);
  const sameNorms = a.clip?.start_type === b.clip?.start_type;

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold tracking-tight">{t("compare.title")}</h1>
      <div className={card + " grid gap-3 sm:grid-cols-2"}>
        {(["a", "b"] as const).map((side) => (
          <label key={side} className={label}>
            {t("compare.pick", { side: side.toUpperCase() })}
            <select
              value={ids[side] ?? ""}
              onChange={(e) => {
                pick(side, e.target.value);
              }}
              className={input + " mt-1"}
            >
              <option value="">{t("compare.choose")}</option>
              {choices.map((c) => (
                <option key={c.clip.id} value={c.clip.id}>
                  {c.label}
                </option>
              ))}
            </select>
          </label>
        ))}
        <p className="text-xs text-stone-500 sm:col-span-2 dark:text-stone-400">{t("compare.hint")}</p>
      </div>

      {(["a", "b"] as const).map((side) => {
        const bundle = side === "a" ? a : b;
        return ids[side] !== undefined && bundle.clip && !bundle.done ? (
          <p key={side} role="alert" className="text-sm text-amber-700 dark:text-amber-400">
            {t("compare.notReady", { side: side.toUpperCase() })}
          </p>
        ) : null;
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
          {a.track && b.track && ids.a !== undefined && ids.b !== undefined && (
            <DualPlayer
              key={`${String(ids.a)}-${String(ids.b)}`}
              a={{ src: `/api/clips/${String(ids.a)}/video`, track: a.track, label: la.label }}
              b={{ src: `/api/clips/${String(ids.b)}/video`, track: b.track, label: lb.label }}
              pairs={pairs}
              onTime={onTime}
            />
          )}
          <div className={card}>
            {shared && <PhaseChart a={la} b={lb} anchors={shared} time={time} />}
          </div>
          {a.report && b.report && catalog.data && (
            <div className={card}>
              {!sameNorms && (
                <p className="mb-2 text-xs text-amber-700 dark:text-amber-400">{t("compare.mixedStarts")}</p>
              )}
              <DeltaTable a={a.report} b={b.report} catalog={catalog.data} sameNorms={sameNorms} />
            </div>
          )}
        </>
      )}
    </div>
  );
}
