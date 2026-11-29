import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import type { ClipRead, SessionRead } from "./client";
import { keys, storeClip } from "./queries";

const TERMINAL = new Set<ClipRead["status"]>(["done", "failed"]);
/** Delay before reopening a stream the server closed with an error (restart, proxy 502). */
export const REOPEN_MS = 3_000;

export function isActive(clip: ClipRead): boolean {
  return !TERMINAL.has(clip.status);
}

/**
 * Follow the analyses of a session through one server-sent event stream
 * (`/api/sessions/{id}/progress`) and keep the cached session up to date. One stream per session,
 * not per clip: browsers allow only ~6 connections per server.
 */
export function useSessionProgress(session: SessionRead): void {
  const client = useQueryClient();
  const active = session.clips.some(isActive);
  const id = session.id;
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!active) return;
    const refresh = () => {
      void client.invalidateQueries({ queryKey: keys.session(id) });
      void client.invalidateQueries({ queryKey: keys.sessions, exact: true });
    };
    const source = new EventSource(`/api/sessions/${id}/progress`);
    let reopen: ReturnType<typeof setTimeout> | undefined;
    source.addEventListener("clip", (e: MessageEvent<string>) => {
      const clip = JSON.parse(e.data) as ClipRead;
      storeClip(client, clip);
      if (!isActive(clip)) void client.invalidateQueries({ queryKey: keys.sessions, exact: true });
    });
    source.addEventListener("removed", refresh);
    // `end`: nothing left to follow; `deleted`: the session is gone. Close, or EventSource reconnects.
    for (const last of ["end", "deleted"]) {
      source.addEventListener(last, () => {
        source.close();
        refresh();
      });
    }
    source.addEventListener("error", () => {
      // A dropped connection is retried by EventSource itself; an error answer closes it for good.
      if (source.readyState !== EventSource.CLOSED) return;
      refresh();
      reopen = setTimeout(() => {
        setAttempt((n) => n + 1);
      }, REOPEN_MS);
    });
    return () => {
      clearTimeout(reopen);
      source.close();
    };
  }, [active, id, client, attempt]);
}
