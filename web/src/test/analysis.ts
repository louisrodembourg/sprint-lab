import { http, HttpResponse } from "msw";

import type { CatalogEntry, PoseTrack, Report } from "../api/client";
import catalogJson from "./fixtures/catalog.json";
import reportJson from "./fixtures/report.json";
import { clip, server, url } from "./server";

/**
 * A real report: `sprintlab analyze` on the synthetic block start of the Python tests
 * (`synthetic_start(realistic=True)`), and the block-start metric catalogue of the API.
 */
export const REPORT = reportJson as unknown as Report;
export const CATALOG = catalogJson as unknown as CatalogEntry[];

/** 126 frames at 60 fps like the report, with a two-point "skeleton". */
export const TRACK: PoseTrack = {
  width: 1280,
  height: 720,
  names: ["left_hip", "left_knee"],
  links: [["left_hip", "left_knee"]],
  sides: { left_hip: "left", left_knee: "left" },
  frame: Array.from({ length: 126 }, (_, i) => i),
  t: Array.from({ length: 126 }, (_, i) => i / 60),
  xy: Array.from({ length: 126 }, (_, i) => [[600 + i, 300], i % 2 ? null : [610 + i, 420]]),
};

export const DONE = clip({ id: 1, session_id: 2, filename: "synthetic-start.mp4", start_type: "blocks", status: "done", verdict: "ok" });

export function serveAnalysis(report: Report = REPORT) {
  server.use(
    http.get(url("/api/clips/1"), () => HttpResponse.json(DONE)),
    http.get(url("/api/clips/1/report"), () => HttpResponse.json(report)),
    http.get(url("/api/clips/1/keypoints"), () => HttpResponse.json(TRACK)),
    http.get(url("/api/catalog"), ({ request }) =>
      new URL(request.url).searchParams.get("start_type") === "blocks"
        ? HttpResponse.json(CATALOG)
        : HttpResponse.json({ detail: "wrong start type" }, { status: 422 }),
    ),
  );
}
