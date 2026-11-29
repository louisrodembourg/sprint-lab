/** Frame lookup on the decoded-frame times of a clip (PTS, never index / fps). */

/** Index of the frame shown at `time`: the last one whose time is <= `time` (clamped). */
export function frameAt(times: readonly number[], time: number): number {
  let lo = 0;
  let hi = times.length - 1;
  if (hi < 0) return -1;
  if (time <= (times[0] ?? 0)) return 0;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if ((times[mid] ?? Infinity) <= time + 1e-6) lo = mid;
    else hi = mid - 1;
  }
  return lo;
}

/**
 * The time to seek to so that frame `index` is displayed: a little after its start, never past
 * the next frame (browsers show the frame whose PTS is at or before `currentTime`).
 */
export function seekTime(times: readonly number[], index: number): number {
  const i = Math.max(0, Math.min(times.length - 1, index));
  const t = times[i] ?? 0;
  const next = times[i + 1];
  return next === undefined ? t + 0.001 : t + Math.min(0.002, (next - t) / 4);
}
