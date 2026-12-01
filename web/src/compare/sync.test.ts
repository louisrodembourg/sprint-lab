import { describe, expect, it } from "vitest";

import { REPORT } from "../test/analysis";
import { anchorsOf, commonAnchors, mapTime, normalise, phaseOf, spanRatio } from "./sync";

describe("piecewise sync on events", () => {
  const a = [
    { key: "first_movement", t: 1.0 },
    { key: "front_foot_off", t: 1.4 },
    { key: "touchdown_1", t: 1.5 },
  ];
  const b = [
    { key: "first_movement", t: 2.0 },
    { key: "rear_foot_off", t: 2.1 },
    { key: "front_foot_off", t: 2.6 },
    { key: "touchdown_1", t: 2.7 },
  ];

  it("maps A's time to B linearly between shared events, at the same speed outside", () => {
    const pairs = commonAnchors(a, b);
    expect(pairs.map((p) => p.key)).toEqual(["first_movement", "front_foot_off", "touchdown_1"]);
    expect(mapTime(pairs, 1.0)).toBeCloseTo(2.0);
    expect(mapTime(pairs, 1.2)).toBeCloseTo(2.3); // B's block phase lasts 0.6 s, A's 0.4 s
    expect(mapTime(pairs, 1.5)).toBeCloseTo(2.7);
    expect(mapTime(pairs, 0.5)).toBeCloseTo(1.5);
    expect(mapTime(pairs, 2.0)).toBeCloseTo(3.2);
    expect(mapTime([], 0.7)).toBe(0.7);
    // Unknown slow motion: outside the events, follow their average speed, not real time.
    const slow = [
      { ta: 1, tb: 8 },
      { ta: 2, tb: 16 },
    ];
    expect(spanRatio(slow)).toBe(8);
    expect(mapTime(slow, 0.5, spanRatio(slow))).toBeCloseTo(4);
    expect(mapTime(slow, 2.5, spanRatio(slow))).toBeCloseTo(20);
    expect(spanRatio([])).toBe(1);
  });

  it("puts each phase between consecutive events on [k, k+1]", () => {
    expect(phaseOf(a, 1.2)).toBeCloseTo(0.5);
    expect(phaseOf(a, 1.45)).toBeCloseTo(1.5);
    expect(phaseOf(a, 0.9)).toBeUndefined();
    const curve = { curve_id: "trunk", name_en: "", name_fr: "", unit: "deg" as const, t: [0.9, 1.2, 1.45], values: [1, null, 3] };
    expect(normalise(curve, a)).toEqual([{ x: 1.5, v: 3 }]);
  });

  it("reads the anchors of a report in start order", () => {
    const keys = anchorsOf(REPORT.events).map((x) => x.key);
    expect(keys.slice(0, 4)).toEqual(["first_movement", "rear_foot_off", "front_foot_off", "touchdown_1"]);
    expect(keys).toHaveLength(11);
    expect(anchorsOf(null)).toEqual([]);
    const ts = anchorsOf(REPORT.events).map((x) => x.t);
    expect(ts).toEqual([...ts].sort((x, y) => x - y));
  });
});
