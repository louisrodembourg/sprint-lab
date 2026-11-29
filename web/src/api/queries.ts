import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, type ClipRead, type Schemas, type SessionRead, unwrap } from "./client";

export type SessionCreate = Schemas["SessionCreate"];

export const keys = {
  health: ["health"] as const,
  sessions: ["sessions"] as const,
  session: (id: number) => ["sessions", id] as const,
  report: (clipId: number) => ["report", clipId] as const,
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
    staleTime: Infinity, // a report never changes once written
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
      client.removeQueries({ queryKey: keys.report(clipId) });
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
