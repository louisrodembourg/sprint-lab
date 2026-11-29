import { useQuery } from "@tanstack/react-query";

import { api, unwrap } from "./client";

export const keys = {
  health: ["health"] as const,
  sessions: ["sessions"] as const,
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
