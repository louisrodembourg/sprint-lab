import "@testing-library/jest-dom/vitest";

import { cleanup } from "@testing-library/react";
import { afterAll, afterEach, beforeAll, beforeEach, vi } from "vitest";

import i18n from "../i18n";
import { FakeEventSource } from "./eventSource";
import { server } from "./server";

/** jsdom has no matchMedia: light OS theme unless a test says otherwise. */
export function mockSystemDark(dark: boolean): void {
  const listeners = new Set<() => void>();
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: dark,
    media: query,
    addEventListener: (_: string, f: () => void) => listeners.add(f),
    removeEventListener: (_: string, f: () => void) => listeners.delete(f),
  }));
}

beforeAll(() => {
  server.listen({ onUnhandledFrame: "error" });
});
beforeEach(async () => {
  mockSystemDark(false);
  FakeEventSource.instances = [];
  vi.stubGlobal("EventSource", FakeEventSource);
  localStorage.clear();
  document.documentElement.className = "";
  await i18n.changeLanguage("fr");
});
afterEach(() => {
  cleanup();
  server.resetHandlers();
  vi.unstubAllGlobals();
});
afterAll(() => {
  server.close();
});
