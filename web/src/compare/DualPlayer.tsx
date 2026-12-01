import { type KeyboardEvent, useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import type { PoseTrack } from "../api/client";
import { Segmented } from "../components/Segmented";
import { subtle } from "../components/ui";
import { frameAt, seekTime } from "../player/frames";
import { useFrameClock, useSkeletonCanvas } from "../player/hooks";
import { mapTime, spanRatio } from "./sync";

export interface Side {
  src: string;
  track: PoseTrack;
  label: string;
  /** Real seconds per video second (< 1 for a slow-motion elite clip). */
  timeScale: number;
}

interface Props {
  a: Side;
  b: Side;
  pairs: { ta: number; tb: number }[];
  onTime: (time: number) => void;
  /** a clock is not known to be real time: outside the events, follow their average speed */
  unknownClock?: boolean;
}

type Mode = "side" | "overlay";
const SPEEDS = ["0.25", "0.5", "1"] as const;

/**
 * Two videos, B following A: A plays or steps, and every frame A shows moves B (always paused)
 * to the matching instant, mapped piecewise between the shared events.
 */
export function DualPlayer({ a, b, pairs, onTime, unknownClock = false }: Props) {
  const { t } = useTranslation();
  const refA = useRef<HTMLVideoElement>(null);
  const refB = useRef<HTMLVideoElement>(null);
  const canvasA = useRef<HTMLCanvasElement>(null);
  const canvasB = useRef<HTMLCanvasElement>(null);
  const [mode, setMode] = useState<Mode>("side");
  const [opacity, setOpacity] = useState(50);
  const [skeleton, setSkeleton] = useState(true);
  const [playing, setPlaying] = useState(false);

  // Latest props in a ref: `follow` stays the same function, so the frame clock never re-subscribes.
  const outside = unknownClock ? spanRatio(pairs) : 1;
  const latest = useRef({ pairs, onTime, times: b.track.t, scaleA: a.timeScale, scaleB: b.timeScale, outside });
  useEffect(() => {
    latest.current = { pairs, onTime, times: b.track.t, scaleA: a.timeScale, scaleB: b.timeScale, outside };
  });
  const follow = useCallback((ta: number) => {
    const { pairs: p, onTime: report, times, scaleA, scaleB, outside: slope } = latest.current;
    report(ta);
    const video = refB.current;
    if (video === null) return;
    // Event times are real times: A's video time → real → B's real time → B's video time.
    const target = seekTime(times, frameAt(times, mapTime(p, ta * scaleA, slope) / scaleB));
    if (Math.abs(video.currentTime - target) > 0.004) video.currentTime = target;
  }, []);
  const indexA = useFrameClock(refA, a.track.t, follow);
  const indexB = useFrameClock(refB, b.track.t);
  useSkeletonCanvas(canvasA, a.track, indexA, skeleton);
  useSkeletonCanvas(canvasB, b.track, indexB, skeleton);

  const [speed, setSpeed] = useState<(typeof SPEEDS)[number]>("0.25");
  useEffect(() => {
    if (refA.current) refA.current.playbackRate = Number(speed);
  }, [speed]);

  const step = (delta: number) => {
    const video = refA.current;
    if (video === null) return;
    video.pause();
    video.currentTime = seekTime(a.track.t, frameAt(a.track.t, video.currentTime) + delta);
  };
  const toggle = () => {
    const video = refA.current;
    if (video === null) return;
    if (video.paused) video.play().catch(() => undefined);
    else video.pause();
  };
  const onKey = (e: KeyboardEvent) => {
    if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
      e.preventDefault();
      step(e.key === "ArrowLeft" ? -1 : 1);
    } else if (e.key === " ") {
      e.preventDefault();
      toggle();
    }
  };

  const overlay = mode === "overlay";
  const surface = (side: "a" | "b", s: Side) => (
    <div
      className={
        "relative overflow-hidden rounded-xl " + (overlay && side === "b" ? "size-full" : "bg-black")
      }
      style={{ aspectRatio: `${String(s.track.width)} / ${String(s.track.height)}` }}
    >
      <video
        ref={side === "a" ? refA : refB}
        src={s.src}
        muted
        playsInline
        preload="auto"
        aria-label={`${side.toUpperCase()} · ${s.label}`}
        onPlay={side === "a" ? () => { setPlaying(true); } : undefined}
        onPause={side === "a" ? () => { setPlaying(false); } : undefined}
        onLoadedMetadata={(e) => {
          if (side === "a") e.currentTarget.playbackRate = Number(speed);
        }}
        className="absolute inset-0 size-full object-contain"
      />
      <canvas
        ref={side === "a" ? canvasA : canvasB}
        className="pointer-events-none absolute inset-0 size-full"
      />
      {!overlay && (
        <span
          className="absolute left-2 top-2 rounded px-1.5 py-0.5 text-xs font-semibold text-white"
          style={{ background: side === "a" ? "var(--series-1)" : "var(--series-2)" }}
        >
          {side.toUpperCase()}
        </span>
      )}
    </div>
  );

  return (
    <div className="space-y-2">
      {/* Same element tree in both modes: switching never re-creates the videos. */}
      <div
        tabIndex={0}
        onKeyDown={onKey}
        aria-label={t("analysis.video")}
        className={overlay ? "relative" : "grid gap-3 md:grid-cols-2"}
      >
        {surface("a", a)}
        <div
          data-testid="overlay-b"
          className={overlay ? "absolute inset-0" : ""}
          style={overlay ? { opacity: opacity / 100 } : undefined}
        >
          {surface("b", b)}
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <button type="button" className={subtle} onClick={() => { step(-1); }}>
          <span aria-hidden>⏮</span>
          <span className="sr-only">{t("analysis.prevFrame")}</span>
        </button>
        <button type="button" className={subtle + " min-w-20"} onClick={toggle}>
          {playing ? t("analysis.pause") : t("analysis.play")}
        </button>
        <button type="button" className={subtle} onClick={() => { step(1); }}>
          <span aria-hidden>⏭</span>
          <span className="sr-only">{t("analysis.nextFrame")}</span>
        </button>
        <span className="font-mono text-xs tabular-nums text-stone-600 dark:text-stone-400">
          {t("compare.frames", { a: a.track.frame[indexA] ?? 0, b: b.track.frame[indexB] ?? 0 })}
        </span>
        <span className="ml-auto flex flex-wrap items-center gap-3">
          {overlay && (
            <label className="flex items-center gap-1.5 text-xs">
              {t("compare.opacity")}
              <input
                type="range"
                min={0}
                max={100}
                value={opacity}
                onChange={(e) => {
                  setOpacity(Number(e.target.value));
                }}
                className="accent-track-600"
              />
            </label>
          )}
          <label className="flex items-center gap-1.5 text-xs">
            <input
              type="checkbox"
              checked={skeleton}
              onChange={(e) => {
                setSkeleton(e.target.checked);
              }}
              className="accent-track-600"
            />
            {t("analysis.skeleton")}
          </label>
          <Segmented
            label={t("analysis.speed")}
            value={speed}
            options={SPEEDS.map((v) => ({ value: v, label: `×${v}` }))}
            onChange={setSpeed}
          />
          <Segmented
            label={t("compare.mode")}
            value={mode}
            options={[
              { value: "side", label: t("compare.sideBySide") },
              { value: "overlay", label: t("compare.overlay") },
            ]}
            onChange={setMode}
          />
        </span>
      </div>
    </div>
  );
}
