import { useTranslation } from "react-i18next";

import type { StartEvents } from "../../api/client";
import { SIDE_COLORS } from "../../player/skeleton";
import { eventLabel } from "./eventLabels";
import { formatNumber } from "./format";

interface Props {
  events: StartEvents;
  duration: number;
  time: number;
  onSeek: (time: number) => void;
}

/** Start events and ground contacts on the clip's time axis; click one to show it in the video. */
export function Timeline({ events, duration, time, onSeek }: Props) {
  const { t, i18n } = useTranslation();
  const n = (v: number) => formatNumber(v, 3, i18n.language);
  const span = duration > 0 ? duration : 1;
  const pct = (s: number) => `${(100 * Math.min(Math.max(s / span, 0), 1)).toFixed(3)}%`;
  const points = events.events.filter((e) => e.name !== "touchdown" && e.name !== "toe_off");
  const [setFrom = 0, setTo = 0] = events.set_window;

  return (
    <section aria-labelledby="timeline-title">
      <h2 id="timeline-title" className="mb-2 text-sm font-medium">
        {t("analysis.timeline")}
      </h2>
      <div className="relative h-16 rounded-lg bg-stone-100 dark:bg-stone-800/60">
        <div
          aria-hidden
          className="absolute top-0 h-7 rounded-l-lg bg-stone-200 dark:bg-stone-700/60"
          style={{ left: pct(setFrom), width: `calc(${pct(setTo)} - ${pct(setFrom)})` }}
        />
        {points.map((e) => (
          <button
            key={`${e.name}-${String(e.frame)}`}
            type="button"
            title={`${eventLabel(e, t)} · ${n(e.t)} s ± ${formatNumber(e.uncertainty_s * 1000, 0, i18n.language)} ms`}
            aria-label={eventLabel(e, t)}
            onClick={() => {
              onSeek(e.t);
            }}
            className="absolute top-1 size-5 -translate-x-1/2 rounded-full border-2 border-white bg-stone-700 hover:scale-125 dark:border-stone-900 dark:bg-stone-300"
            style={{ left: pct(e.t) }}
          />
        ))}
        {events.contacts.map((c) => (
          <button
            key={c.step}
            type="button"
            title={`${t("events.contact", { step: c.step, side: t(`sides.${c.side as "left"}`) })} · ${n(c.touchdown.t)}–${n(c.toe_off.t)} s`}
            aria-label={t("events.contact", { step: c.step, side: t(`sides.${c.side as "left"}`) })}
            onClick={() => {
              onSeek(c.touchdown.t);
            }}
            className="absolute bottom-1.5 h-5 rounded text-[10px] font-medium leading-5 text-white hover:brightness-110"
            style={{
              left: pct(c.touchdown.t),
              width: `calc(${pct(c.toe_off.t)} - ${pct(c.touchdown.t)})`,
              background: SIDE_COLORS[c.side === "left" ? "left" : "right"],
            }}
          >
            {c.step}
          </button>
        ))}
        <div
          aria-hidden
          data-testid="timeline-cursor"
          className="pointer-events-none absolute inset-y-0 w-0.5 bg-track-600"
          style={{ left: pct(time) }}
        />
      </div>
    </section>
  );
}
