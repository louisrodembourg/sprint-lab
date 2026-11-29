import type { PoseTrack } from "../api/client";

/** Same colours as the server-rendered overlay (src/sprintlab/render.py, there in BGR). */
export const SIDE_COLORS = {
  left: "rgb(40 140 235)",
  right: "rgb(255 140 40)",
  center: "rgb(230 230 230)",
} as const;

/**
 * Draw the skeleton of frame `index` on a canvas laid over the video. Keypoints are in upright
 * source pixels; the canvas has the source aspect ratio, so one scale factor maps them.
 */
export function drawSkeleton(ctx: CanvasRenderingContext2D, track: PoseTrack, index: number) {
  const { width, height } = ctx.canvas;
  ctx.clearRect(0, 0, width, height);
  const points = track.xy[index];
  if (points === undefined) return;
  const scale = width / track.width;
  const at = new Map<string, [number, number]>();
  track.names.forEach((name, k) => {
    const [x, y] = points[k] ?? [];
    if (x !== undefined && y !== undefined) at.set(name, [x * scale, y * scale]);
  });
  const px = Math.max(1, width / 640);
  ctx.lineCap = "round";
  for (const [a = "", b = ""] of track.links) {
    const pa = at.get(a);
    const pb = at.get(b);
    if (pa === undefined || pb === undefined) continue;
    // A side's segment is drawn in its colour; a segment across sides (hips) as the centre.
    const side = track.sides[a] === track.sides[b] ? (track.sides[a] ?? "center") : "center";
    ctx.strokeStyle = "rgb(0 0 0 / 0.55)";
    ctx.lineWidth = 4.5 * px;
    ctx.beginPath();
    ctx.moveTo(...pa);
    ctx.lineTo(...pb);
    ctx.stroke();
    ctx.strokeStyle = SIDE_COLORS[side];
    ctx.lineWidth = 2.5 * px;
    ctx.stroke();
  }
  for (const [name, [x, y]] of at) {
    ctx.fillStyle = SIDE_COLORS[track.sides[name] ?? "center"];
    ctx.beginPath();
    ctx.arc(x, y, 3 * px, 0, 2 * Math.PI);
    ctx.fill();
  }
}
