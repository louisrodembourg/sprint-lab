import { type KeyboardEvent, type RefObject, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import type { PoseTrack } from "../../api/client";
import { frameAt, seekTime } from "../../player/frames";
import { drawSkeleton } from "../../player/skeleton";
import { Segmented } from "../Segmented";
import { formatNumber } from "./format";
import { subtle } from "../ui";

const SPEEDS = ["0.25", "0.5", "1"] as const;
/** Not in every browser yet (the DOM types assume it is). */
const FRAME_CALLBACKS = "requestVideoFrameCallback" in HTMLVideoElement.prototype;

interface Props {
  src: string;
  track: PoseTrack;
  videoRef: RefObject<HTMLVideoElement | null>;
  /** Called with the media time of every frame put on screen. */
  onTime: (time: number) => void;
}

/**
 * The browser video with the skeleton drawn on a canvas above it, frame-accurately: each frame
 * presented (`requestVideoFrameCallback`) gives its media time, looked up in the keypoint times.
 */
export function VideoPlayer({ src, track, videoRef, onTime }: Props) {
  const { t, i18n } = useTranslation();
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [index, setIndex] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [skeleton, setSkeleton] = useState(true);
  const [speed, setSpeed] = useState<(typeof SPEEDS)[number]>("0.25");
  const [failed, setFailed] = useState(false);

  // Follow the frames on screen.
  useEffect(() => {
    const video = videoRef.current;
    if (video === null) return;
    const show = (time: number) => {
      setIndex(frameAt(track.t, time));
      onTime(time);
    };
    if (FRAME_CALLBACKS) {
      let handle = 0;
      const tick: VideoFrameRequestCallback = (_now, meta) => {
        show(meta.mediaTime);
        handle = video.requestVideoFrameCallback(tick);
      };
      handle = video.requestVideoFrameCallback(tick);
      return () => {
        video.cancelVideoFrameCallback(handle);
      };
    }
    // Fallback (older browsers): a few updates per second, not frame-accurate while playing.
    const onEvent = () => {
      show(video.currentTime);
    };
    const events = ["timeupdate", "seeked", "loadeddata"] as const;
    for (const e of events) video.addEventListener(e, onEvent);
    return () => {
      for (const e of events) video.removeEventListener(e, onEvent);
    };
  }, [videoRef, track, onTime]);

  // Draw the skeleton of the frame on screen, at the canvas' device resolution.
  useEffect(() => {
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx) return;
    const draw = () => {
      const ratio = window.devicePixelRatio || 1;
      const w = Math.round(canvas.clientWidth * ratio);
      const h = Math.round(canvas.clientHeight * ratio);
      if (canvas.width !== w || canvas.height !== h) {
        canvas.width = w;
        canvas.height = h;
      }
      if (skeleton) drawSkeleton(ctx, track, index);
      else ctx.clearRect(0, 0, w, h);
    };
    draw();
    const resize = new ResizeObserver(draw);
    resize.observe(canvas);
    return () => {
      resize.disconnect();
    };
  }, [track, index, skeleton]);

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
            onClick={toggle}
            className="absolute inset-0 size-full object-contain"
          />
        )}
        <canvas
          ref={canvasRef}
          data-testid="overlay"
          className="pointer-events-none absolute inset-0 size-full"
        />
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
