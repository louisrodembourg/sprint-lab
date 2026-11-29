import { describe, expect, it } from "vitest";

import { TRACK } from "../test/analysis";
import { drawSkeleton } from "./skeleton";

function recorder(width: number) {
  const calls: string[] = [];
  const state: Record<string | symbol, unknown> = { canvas: { width, height: (width * 720) / 1280 } };
  const ctx = new Proxy(
    state,
    {
      get(target, key) {
        if (key in target) return target[key];
        return (...args: number[]) => calls.push(`${String(key)}(${args.map((a) => Math.round(a)).join(",")})`);
      },
      set(target, key, value) {
        target[key] = value;
        return true;
      },
    },
  );
  return { ctx: ctx as unknown as CanvasRenderingContext2D, calls };
}

describe("skeleton overlay", () => {
  it("scales source pixels to the canvas and skips missing keypoints", () => {
    const { ctx, calls } = recorder(640); // half the source width
    drawSkeleton(ctx, TRACK, 0);
    expect(calls).toContain("moveTo(300,150)");
    expect(calls).toContain("lineTo(305,210)");
    const odd = recorder(640);
    drawSkeleton(odd.ctx, TRACK, 1); // the knee is missing: one point, no segment
    expect(odd.calls.filter((c) => c.startsWith("moveTo"))).toHaveLength(0);
    expect(odd.calls.filter((c) => c.startsWith("arc"))).toHaveLength(1);
    const none = recorder(640);
    drawSkeleton(none.ctx, TRACK, 999);
    expect(none.calls).toEqual(["clearRect(0,0,640,360)"]);
  });
});
