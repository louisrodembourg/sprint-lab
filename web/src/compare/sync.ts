import type { Schemas, StartEvents } from "../api/client";

type Curve = Schemas["Curve"];

/**
 * Anything that can be compared: one of the athlete's clips now, an elite reference clip later
 * (Phase 3). Only times of named events and curves are needed, never per-frame data of the other.
 */
export interface ClipLike {
  id: string;
  label: string;
  anchors: Anchor[];
  curves: Curve[];
}

/** A named instant used to line two starts up ("touchdown_1", "front_foot_off"…). */
export interface Anchor {
  key: string;
  t: number;
}

/** Order of the anchors along a start; the sync uses those present in both clips. */
export const ANCHOR_ORDER = [
  "first_movement",
  "rear_foot_off",
  "front_foot_off",
  ...[1, 2, 3, 4].flatMap((s) => [`touchdown_${String(s)}`, `toe_off_${String(s)}`]),
] as const;

/** The anchors of a report's events, in start order, with strictly increasing times. */
export function anchorsOf(events: StartEvents | null | undefined): Anchor[] {
  if (!events) return [];
  const found = new Map<string, number>();
  for (const e of events.events) {
    if (e.name === "touchdown" || e.name === "toe_off") {
      if (e.step != null) found.set(`${e.name}_${String(e.step)}`, e.t);
    } else {
      found.set(e.name, e.t);
    }
  }
  const out: Anchor[] = [];
  for (const key of ANCHOR_ORDER) {
    const t = found.get(key);
    if (t !== undefined && (out.length === 0 || t > (out.at(-1)?.t ?? -Infinity))) out.push({ key, t });
  }
  return out;
}

/** Anchors present in both clips, as pairs of times, kept increasing in both. */
export function commonAnchors(a: Anchor[], b: Anchor[]): { key: string; ta: number; tb: number }[] {
  const tb = new Map(b.map((x) => [x.key, x.t]));
  const out: { key: string; ta: number; tb: number }[] = [];
  for (const { key, t } of a) {
    const other = tb.get(key);
    const last = out.at(-1);
    if (other !== undefined && (last === undefined || (t > last.ta && other > last.tb))) {
      out.push({ key, ta: t, tb: other });
    }
  }
  return out;
}

/**
 * Time in B matching time `t` in A: linear between common anchors (piecewise sync on events),
 * same speed (slope 1) before the first and after the last one. Without anchors, `t` itself.
 */
export function mapTime(
  pairs: { ta: number; tb: number }[],
  t: number,
  /** B seconds per A second outside the shared events (1: both clocks are real time). */
  outside = 1,
): number {
  const first = pairs[0];
  const last = pairs.at(-1);
  if (first === undefined || last === undefined) return t * outside;
  if (t <= first.ta) return first.tb + (t - first.ta) * outside;
  if (t >= last.ta) return last.tb + (t - last.ta) * outside;
  for (let i = 1; i < pairs.length; i++) {
    const p = pairs[i - 1];
    const q = pairs[i];
    if (p && q && t <= q.ta) return p.tb + ((t - p.ta) / (q.ta - p.ta)) * (q.tb - p.tb);
  }
  return t;
}

/**
 * Speed of B's clock against A's over the shared events: used outside them when a clock is not
 * known to be real time (posture-only clip of unknown slow motion). 1 without two events.
 */
export function spanRatio(pairs: { ta: number; tb: number }[]): number {
  const first = pairs[0];
  const last = pairs.at(-1);
  if (first === undefined || last === undefined || last.ta <= first.ta) return 1;
  return (last.tb - first.tb) / (last.ta - first.ta);
}

/**
 * Phase-normalised time: anchor k is at k, a time between anchors k and k+1 is k + fraction.
 * Outside the anchors: undefined (the start before the first move, the run after the last).
 */
export function phaseOf(anchors: Anchor[], t: number): number | undefined {
  for (let k = 1; k < anchors.length; k++) {
    const p = anchors[k - 1];
    const q = anchors[k];
    if (p && q && t >= p.t && t <= q.t) return k - 1 + (t - p.t) / (q.t - p.t);
  }
  return undefined;
}

/** A curve on the phase axis of `anchors` (points outside the anchors are dropped). */
export function normalise(curve: Curve, anchors: Anchor[]): { x: number; v: number }[] {
  const out: { x: number; v: number }[] = [];
  curve.values.forEach((v, i) => {
    const t = curve.t[i];
    if (v === null || t === undefined) return;
    const x = phaseOf(anchors, t);
    if (x !== undefined) out.push({ x, v });
  });
  return out;
}

/** The anchors of A restricted to those also in B, for a shared phase axis. */
export function sharedAnchors(a: ClipLike, b: ClipLike): { a: Anchor[]; b: Anchor[] } {
  const pairs = commonAnchors(a.anchors, b.anchors);
  return {
    a: pairs.map((p) => ({ key: p.key, t: p.ta })),
    b: pairs.map((p) => ({ key: p.key, t: p.tb })),
  };
}
