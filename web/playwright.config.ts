import { fileURLToPath } from "node:url";

import { defineConfig, devices } from "@playwright/test";

/**
 * End to end: the built app served by FastAPI (as in Docker), with the synthetic pose model
 * (no weights, a known block start) and a throwaway data folder.
 */
const PORT = 8799;
const repo = fileURLToPath(new URL("..", import.meta.url));

export default defineConfig({
  testDir: "e2e",
  timeout: 120_000,
  fullyParallel: false,
  workers: 1,
  reporter: process.env.CI ? [["github"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: `http://127.0.0.1:${String(PORT)}`,
    locale: "fr-FR",
    viewport: { width: 1280, height: 900 },
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  globalSetup: "./e2e/global-setup.ts",
  webServer: {
    command: `uv run sprintlab serve --port ${String(PORT)}`,
    cwd: repo,
    url: `http://127.0.0.1:${String(PORT)}/api/health`,
    timeout: 120_000,
    reuseExistingServer: false,
    env: {
      SPRINTLAB_POSE_MODEL: "synthetic",
      SPRINTLAB_WEB_DIST: "web/dist",
      SPRINTLAB_APP_DATA: "web/e2e/.data",
    },
  },
});
