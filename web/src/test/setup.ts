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

// jsdom does not play media: play/pause only toggle `paused` and fire the events React listens to.
Object.defineProperty(HTMLMediaElement.prototype, "paused", {
  configurable: true,
  get(this: HTMLMediaElement & { _playing?: boolean }) {
    return !this._playing;
  },
});
HTMLMediaElement.prototype.play = function (this: HTMLMediaElement & { _playing?: boolean }) {
  this._playing = true;
  this.dispatchEvent(new Event("play"));
  return Promise.resolve();
};
HTMLMediaElement.prototype.pause = function (this: HTMLMediaElement & { _playing?: boolean }) {
  this._playing = false;
  this.dispatchEvent(new Event("pause"));
};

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
