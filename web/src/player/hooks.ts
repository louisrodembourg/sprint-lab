import { type RefObject, useEffect, useState } from "react";

import type { PoseTrack } from "../api/client";
import { frameAt } from "./frames";
import { drawSkeleton } from "./skeleton";

/** Not in every browser yet (the DOM types assume it is). */
const FRAME_CALLBACKS = "requestVideoFrameCallback" in HTMLVideoElement.prototype;

/**
 * The index (in `times`) of the frame on screen, frame-accurately: every presented frame's media
 * time (`requestVideoFrameCallback`) is looked up by PTS. `onTime` gets that media time.
 * Seeks are also caught by `seeked`. Without frame callbacks (older browsers), `timeupdate`:
 * not frame-accurate while playing.
 */
export function useFrameClock(
  videoRef: RefObject<HTMLVideoElement | null>,
  times: readonly number[],
  onTime?: (time: number) => void,
): number {
  const [index, setIndex] = useState(0);
  useEffect(() => {
    const video = videoRef.current;
    if (video === null) return;
    const show = (time: number) => {
      setIndex(frameAt(times, time));
      onTime?.(time);
    };
    // A seek while paused lands on a frame even if no frame callback fires for it (some
    // browsers, headless ones): `currentTime` is then exactly the time we sought.
    const onEvent = () => {
      show(video.currentTime);
    };
    const events = FRAME_CALLBACKS
      ? (["seeked", "loadeddata"] as const)
      : (["timeupdate", "seeked", "loadeddata"] as const);
    for (const e of events) video.addEventListener(e, onEvent);
    let handle = 0;
    const tick: VideoFrameRequestCallback = (_now, meta) => {
      show(meta.mediaTime);
      handle = video.requestVideoFrameCallback(tick);
    };
    if (FRAME_CALLBACKS) handle = video.requestVideoFrameCallback(tick);
    return () => {
      for (const e of events) video.removeEventListener(e, onEvent);
      if (FRAME_CALLBACKS) video.cancelVideoFrameCallback(handle);
    };
  }, [videoRef, times, onTime]);
  return index;
}

/** Draw frame `index`'s skeleton on a canvas laid over the video, at device resolution. */
export function useSkeletonCanvas(
  canvasRef: RefObject<HTMLCanvasElement | null>,
  track: PoseTrack,
  index: number,
  visible: boolean,
): void {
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
      if (visible) drawSkeleton(ctx, track, index);
      else ctx.clearRect(0, 0, w, h);
    };
    draw();
    const resize = new ResizeObserver(draw);
    resize.observe(canvas);
    return () => {
      resize.disconnect();
    };
  }, [canvasRef, track, index, visible]);
}
