import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";

import type { ClipRead, SessionRead } from "../api/client";

export const url = (path: string) => new URL(path, globalThis.location.origin).toString();

export const SESSION: SessionRead = {
  id: 1,
  day: "2026-11-29",
  place: "Stade Charléty",
  notes: "",
  created_at: "2026-11-29T18:00:00Z",
  clips: [
    {
      id: 10,
      session_id: 1,
      filename: "IMG_1.MOV",
      start_type: "three_point",
      status: "done",
      step: "",
      verdict: "ok",
      error: null,
      created_at: "2026-11-29T18:01:00Z",
      finished_at: "2026-11-29T18:02:00Z",
    },
    {
      id: 11,
      session_id: 1,
      filename: "IMG_2.MOV",
      start_type: "three_point",
      status: "running",
      step: "pose",
      verdict: null,
      error: null,
      created_at: "2026-11-29T18:03:00Z",
      finished_at: null,
    },
  ],
};

export function clip(over: Partial<ClipRead> = {}): ClipRead {
  return {
    id: 20,
    session_id: 2,
    filename: "start.mov",
    start_type: "three_point",
    status: "queued",
    step: "",
    verdict: null,
    error: null,
    created_at: "2026-11-29T18:01:00Z",
    finished_at: null,
    ...over,
  };
}

/** Default answers of the API; a test overrides one with `server.use(...)`. */
export const server = setupServer(
  http.get(url("/api/health"), () => HttpResponse.json({ status: "ok" })),
  http.get(url("/api/sessions"), () => HttpResponse.json([SESSION])),
  http.get(url("/api/elite"), () => HttpResponse.json([])),
  http.get(url("/api/sessions/:id/summary"), () => HttpResponse.json([])),
  http.get(url("/api/sessions/:id/calibration"), () => HttpResponse.json(null)),
);
