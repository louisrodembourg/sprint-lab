import { execFileSync } from "node:child_process";
import { rmSync } from "node:fs";
import { fileURLToPath } from "node:url";

export const repo = fileURLToPath(new URL("../..", import.meta.url));
export const VIDEO = "web/e2e/.data-video/start.mp4";

/** Write the test video (`npm run e2e` builds the app and empties the data folder first). */
export default function setup() {
  rmSync(`${repo}/web/e2e/.data-video`, { recursive: true, force: true });
  execFileSync("uv", ["run", "python", "-m", "tests.e2e_video", VIDEO], {
    cwd: repo,
    stdio: "inherit",
  });
}
