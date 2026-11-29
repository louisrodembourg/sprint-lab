import type { Messages } from "./types";

export const en: Messages = {
  app: {
    title: "Sprint Lab",
    tagline: "Video analysis of sprint starts",
    disclaimer: "Measured indications with their confidence, not a coach's verdict.",
  },
  nav: { sessions: "Sessions", main: "Main navigation" },
  settings: {
    language: "Language",
    theme: "Theme",
    themes: { system: "System", light: "Light", dark: "Dark" },
  },
  api: {
    online: "Analysis server connected",
    offline: "Analysis server unreachable",
    hint: "Run “uv run sprintlab serve”, then try again.",
    retry: "Try again",
    retrying: "Trying again…",
    error: "The server refused the request",
  },
  sessions: {
    title: "Sessions",
    loading: "Loading sessions…",
    empty: "No session yet.",
    emptyHint: "A session groups the starts filmed on the same day.",
    clips_one: "{{count}} start",
    clips_other: "{{count}} starts",
    noPlace: "Place not set",
  },
  status: {
    uploading: "Uploading",
    queued: "Queued",
    running: "Analysing",
    done: "Done",
    failed: "Failed",
  },
  notFound: { title: "Page not found", back: "Back to sessions" },
};
