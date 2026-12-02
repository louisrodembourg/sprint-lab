import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, type ClipRead, type Schemas, type SessionRead, unwrap } from "./client";

export type SessionCreate = Schemas["SessionCreate"];
export type StartType = ClipRead["start_type"];

export const keys = {
  health: ["health"] as const,
  sessions: ["sessions"] as const,
  session: (id: number) => ["sessions", id] as const,
  /** `done`: the finished clips, so the summary is re-read when an analysis ends. */
  summary: (id: number, done: string) => ["summary", id, done] as const,
  calibration: (id: number) => ["calibration", id] as const,
  report: (clipId: number) => ["report", clipId] as const,
  clip: (clipId: number) => ["clip", clipId] as const,
  track: (clipId: number) => ["track", clipId] as const,
  catalog: (startType: StartType) => ["catalog", startType] as const,
  elite: ["elite"] as const,
  eliteReport: (clipId: string) => ["elite", clipId, "report"] as const,
  eliteTrack: (clipId: string) => ["elite", clipId, "track"] as const,
};

export function useHealth() {
  return useQuery({
    queryKey: keys.health,
    queryFn: ({ signal }) => unwrap(api.GET("/api/health", { signal })),
    refetchInterval: 10_000,
    retry: false,
  });
}

export function useSessions() {
  return useQuery({
    queryKey: keys.sessions,
    queryFn: ({ signal }) => unwrap(api.GET("/api/sessions", { signal })),
  });
}

export function useSession(id: number) {
  return useQuery({
    queryKey: keys.session(id),
    queryFn: ({ signal }) =>
      unwrap(api.GET("/api/sessions/{session_id}", { params: { path: { session_id: id } }, signal })),
  });
}

/** The report of a finished clip (for the inconclusive reasons here, the full page later). */
export function useReport(clipId: number, enabled: boolean) {
  return useQuery({
    queryKey: keys.report(clipId),
    queryFn: ({ signal }) =>
      unwrap(api.GET("/api/clips/{clip_id}/report", { params: { path: { clip_id: clipId } }, signal })),
    enabled,
    staleTime: Infinity, // rewritten only by a re-analysis, which removes this query
  });
}

/** The athlete's own variability over the analysed starts of a session (per start type). */
export function useSessionSummary(session: SessionRead) {
  // Finish times too: a clip analysed again (new calibration) changes the summary.
  const done = session.clips
    .filter((c) => c.status === "done")
    .map((c) => `${String(c.id)}@${c.finished_at ?? ""}`)
    .join(",");
  return useQuery({
    queryKey: keys.summary(session.id, done),
    queryFn: ({ signal }) =>
      unwrap(
        api.GET("/api/sessions/{session_id}/summary", {
          params: { path: { session_id: session.id } },
          signal,
        }),
      ),
    enabled: done !== "",
    staleTime: Infinity, // the key changes when a clip finishes
  });
}

/** POLL_MS: how often a clip page re-reads an unfinished clip (opened while it is analysed). */
export const POLL_MS = 2_000;

export function useClip(clipId: number, enabled = true) {
  return useQuery({
    queryKey: keys.clip(clipId),
    enabled,
    queryFn: ({ signal }) =>
      unwrap(api.GET("/api/clips/{clip_id}", { params: { path: { clip_id: clipId } }, signal })),
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status === undefined || status === "done" || status === "failed" ? false : POLL_MS;
    },
  });
}

/** The filtered keypoints of a finished clip, for the skeleton overlay. */
export function useTrack(clipId: number, enabled: boolean) {
  return useQuery({
    queryKey: keys.track(clipId),
    queryFn: ({ signal }) =>
      unwrap(
        api.GET("/api/clips/{clip_id}/keypoints", { params: { path: { clip_id: clipId } }, signal }),
      ),
    enabled,
    staleTime: Infinity,
  });
}

/** Metric names, definitions and the elite reference applicable to a start type. */
export function useCatalog(startType: StartType) {
  return useQuery({
    queryKey: keys.catalog(startType),
    queryFn: ({ signal }) =>
      unwrap(api.GET("/api/catalog", { params: { query: { start_type: startType } }, signal })),
    staleTime: Infinity,
  });
}

/** The local elite library (training slow motions), usable clips only. */
export function useEliteClips() {
  return useQuery({
    queryKey: keys.elite,
    queryFn: ({ signal }) => unwrap(api.GET("/api/elite", { signal })),
  });
}

export function useEliteReport(clipId: string, enabled: boolean) {
  return useQuery({
    queryKey: keys.eliteReport(clipId),
    queryFn: ({ signal }) =>
      unwrap(api.GET("/api/elite/{clip_id}/report", { params: { path: { clip_id: clipId } }, signal })),
    enabled,
    staleTime: Infinity,
  });
}

export function useEliteTrack(clipId: string, enabled: boolean) {
  return useQuery({
    queryKey: keys.eliteTrack(clipId),
    queryFn: ({ signal }) =>
      unwrap(
        api.GET("/api/elite/{clip_id}/keypoints", { params: { path: { clip_id: clipId } }, signal }),
      ),
    enabled,
    staleTime: Infinity,
  });
}

export function useCreateSession() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: SessionCreate) => unwrap(api.POST("/api/sessions", { body })),
    onSuccess: (session) => {
      client.setQueryData(keys.session(session.id), session);
      void client.invalidateQueries({ queryKey: keys.sessions, exact: true });
    },
  });
}

export function useDeleteSession() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: number) =>
      unwrap(api.DELETE("/api/sessions/{session_id}", { params: { path: { session_id: id } } })),
    onSuccess: (_, id) => {
      client.removeQueries({ queryKey: keys.session(id) });
      void client.invalidateQueries({ queryKey: keys.sessions, exact: true });
    },
  });
}

export function useDeleteClip(sessionId: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (clipId: number) =>
      unwrap(api.DELETE("/api/clips/{clip_id}", { params: { path: { clip_id: clipId } } })),
    onSuccess: (_, clipId) => {
      for (const key of [keys.report(clipId), keys.clip(clipId), keys.track(clipId)]) {
        client.removeQueries({ queryKey: key });
      }
      void client.invalidateQueries({ queryKey: keys.sessions });
    },
    onSettled: () => {
      void client.invalidateQueries({ queryKey: keys.session(sessionId) });
    },
  });
}

/** Put a clip's latest state in the cached session (from an upload answer or a progress event). */
export function storeClip(client: ReturnType<typeof useQueryClient>, clip: ClipRead): void {
  client.setQueryData<SessionRead>(keys.session(clip.session_id), (session) => {
    if (session === undefined) return session;
    const others = session.clips.filter((c) => c.id !== clip.id);
    return { ...session, clips: [...others, clip].sort((a, b) => a.id - b.id) };
  });
}

export type CalibrationInput = Schemas["CalibrationInput"];

/** The cones clicked for a session (null: not calibrated). */
export function useCalibration(sessionId: number) {
  return useQuery({
    queryKey: keys.calibration(sessionId),
    queryFn: ({ signal }) =>
      unwrap(
        api.GET("/api/sessions/{session_id}/calibration", {
          params: { path: { session_id: sessionId } },
          signal,
        }),
      ),
  });
}

/** Save (or with `null` remove) the session's cones; its clips are analysed again. */
export function useSaveCalibration(sessionId: number) {
  const client = useQueryClient();
  const path = { params: { path: { session_id: sessionId } } };
  return useMutation({
    mutationFn: async (body: CalibrationInput | null) => {
      if (body === null) {
        await unwrap(api.DELETE("/api/sessions/{session_id}/calibration", path));
        return null;
      }
      return unwrap(api.PUT("/api/sessions/{session_id}/calibration", { ...path, body }));
    },
    onSuccess: () => {
      const session = client.getQueryData<SessionRead>(keys.session(sessionId));
      for (const clip of session?.clips ?? []) {
        client.removeQueries({ queryKey: keys.report(clip.id) });
      }
      void client.invalidateQueries({ queryKey: keys.calibration(sessionId) });
      void client.invalidateQueries({ queryKey: keys.session(sessionId) });
      void client.invalidateQueries({ queryKey: ["clip"] });
    },
  });
}
