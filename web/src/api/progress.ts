import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";

import type { ClipRead } from "./client";
import { keys, storeClip } from "./queries";

const TERMINAL = new Set<ClipRead["status"]>(["done", "failed"]);

/**
 * Follow a clip's analysis through the server-sent events of `/api/clips/{id}/progress` and keep
 * the cached session up to date. The server ends the stream once the clip is done or failed.
 */
export function useClipProgress(clip: ClipRead): void {
  const client = useQueryClient();
  const active = !TERMINAL.has(clip.status);
  const { id, session_id: sessionId } = clip;

  useEffect(() => {
    if (!active) return;
    const source = new EventSource(`/api/clips/${id}/progress`);
    source.addEventListener("status", (e: MessageEvent<string>) => {
      const next = JSON.parse(e.data) as ClipRead;
      storeClip(client, next);
      if (TERMINAL.has(next.status)) {
        source.close();
        void client.invalidateQueries({ queryKey: keys.sessions, exact: true });
      }
    });
    source.addEventListener("deleted", () => {
      source.close();
      void client.invalidateQueries({ queryKey: keys.session(sessionId) });
    });
    // On a network error EventSource reconnects by itself; the stream resumes with the state.
    return () => {
      source.close();
    };
  }, [active, id, sessionId, client]);
}
