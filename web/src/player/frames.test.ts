import { describe, expect, it } from "vitest";

import { frameAt, seekTime } from "./frames";

// Variable frame rate: 60 fps then a dropped frame.
const T = [0, 1 / 60, 2 / 60, 4 / 60, 5 / 60];

describe("frame lookup", () => {
  it("finds the frame on screen at a time, by PTS", () => {
    expect(frameAt(T, 0)).toBe(0);
    expect(frameAt(T, -1)).toBe(0);
    expect(frameAt(T, 1 / 60)).toBe(1);
    expect(frameAt(T, 3 / 60)).toBe(2); // the dropped frame keeps frame 2 on screen
    expect(frameAt(T, 4 / 60 - 1e-9)).toBe(3); // float noise from the video element
    expect(frameAt(T, 10)).toBe(4);
    expect(frameAt([], 1)).toBe(-1);
  });

  it("seeks inside the wanted frame", () => {
    for (let i = 0; i < T.length; i++) expect(frameAt(T, seekTime(T, i))).toBe(i);
    expect(seekTime(T, 99)).toBeCloseTo(5 / 60 + 0.001);
  });
});
