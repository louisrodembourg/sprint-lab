import { type KeyboardEvent, type RefObject, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import type { PoseTrack } from "../../api/client";
import { frameAt, seekTime } from "../../player/frames";
import { useFrameClock, useSkeletonCanvas } from "../../player/hooks";
import { Segmented } from "../Segmented";
import { formatNumber } from "./format";
import { subtle } from "../ui";

const SPEEDS = ["0.25", "0.5", "1"] as const;

interface Props {
  src: string;
  track: PoseTrack;
  videoRef: RefObject<HTMLVideoElement | null>;
  /** Called with the media time of every frame put on screen. */
  onTime: (time: number) => void;
  /** Pick mode (calibration): a click gives image coordinates instead of play / pause. */
  pick?: { marks: { x: number; y: number; label: string }[]; onPick: (x: number, y: number) => void };
}

/** The browser video with the skeleton drawn above it frame-accurately, and its controls. */
export function VideoPlayer({ src, track, videoRef, onTime, pick }: Props) {
  const { t, i18n } = useTranslation();
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [playing, setPlaying] = useState(false);
  const [skeleton, setSkeleton] = useState(true);
  const [speed, setSpeed] = useState<(typeof SPEEDS)[number]>("0.25");
  const [failed, setFailed] = useState(false);

  const index = useFrameClock(videoRef, track.t, onTime);
  useSkeletonCanvas(canvasRef, track, index, skeleton);

  useEffect(() => {
    if (videoRef.current) videoRef.current.playbackRate = Number(speed);
  }, [speed, videoRef]);

  const step = (delta: number) => {
    const video = videoRef.current;
    if (video === null) return;
    video.pause();
    video.currentTime = seekTime(track.t, frameAt(track.t, video.currentTime) + delta);
  };

  const toggle = () => {
    const video = videoRef.current;
    if (video === null) return;
    // A play interrupted by a pause (frame step) rejects: nothing to report.
    if (video.paused) video.play().catch(() => undefined);
    else video.pause();
  };

  const onKey = (e: KeyboardEvent) => {
    const keys: Record<string, () => void> = {
      ArrowLeft: () => {
        step(-1);
      },
      ArrowRight: () => {
        step(1);
      },
      " ": toggle,
    };
    const action = keys[e.key];
    if (action) {
      e.preventDefault();
      action();
    }
  };

  const frame = track.frame[index] ?? 0;
  const time = track.t[index] ?? 0;
  return (
    <div className="space-y-2">
      <div
        tabIndex={0}
        onKeyDown={onKey}
        aria-label={t("analysis.video")}
        className="relative overflow-hidden rounded-xl bg-black"
        style={{ aspectRatio: `${track.width} / ${track.height}` }}
      >
        {failed ? (
          <p className="absolute inset-0 grid place-items-center text-sm text-stone-300">
            {t("analysis.noVideo")}
          </p>
        ) : (
          <video
            ref={videoRef}
            src={src}
            muted
            playsInline
            preload="auto"
            onPlay={() => {
              setPlaying(true);
            }}
            onPause={() => {
              setPlaying(false);
            }}
            onError={() => {
              setFailed(true);
            }}
            onClick={(e) => {
              if (!pick) {
                toggle();
                return;
              }
              // The box has the image's aspect ratio: a fraction of it is a fraction of the image.
              const box = e.currentTarget.getBoundingClientRect();
              pick.onPick(
                ((e.clientX - box.left) / box.width) * track.width,
                ((e.clientY - box.top) / box.height) * track.height,
              );
            }}
            className={"absolute inset-0 size-full object-contain" + (pick ? " cursor-crosshair" : "")}
          />
        )}
        <canvas
          ref={canvasRef}
          data-testid="overlay"
          className="pointer-events-none absolute inset-0 size-full"
        />
        {pick && (
          <svg
            viewBox={`0 0 ${String(track.width)} ${String(track.height)}`}
            className="pointer-events-none absolute inset-0 size-full"
            aria-hidden
          >
            {pick.marks.map((m, i) => (
              <g key={i}>
                <circle cx={m.x} cy={m.y} r={track.width / 120} className="fill-none stroke-amber-400" strokeWidth={track.width / 400} />
                <text x={m.x} y={m.y - track.width / 80} textAnchor="middle" fontSize={track.width / 50} className="fill-amber-300">
                  {m.label}
                </text>
              </g>
            ))}
          </svg>
        )}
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
          {t("analysis.frame", { frame })} · {formatNumber(time, 3, i18n.language)} s
        </span>
        <span className="ml-auto flex items-center gap-3">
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
            options={SPEEDS.map((s) => ({ value: s, label: `×${s}` }))}
            onChange={setSpeed}
          />
        </span>
      </div>
    </div>
  );
}
