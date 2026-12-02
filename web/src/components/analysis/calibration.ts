/** A cone clicked on the video: image pixels and its distance as typed (metres). */
export interface Point {
  x: number;
  y: number;
  distance: string;
}

/** Default distances of the capture protocol, in click order. */
const DEFAULT_M = [0, 2, 5, 10];

export const nextDistance = (points: Point[]) => String(DEFAULT_M[points.length] ?? "");
