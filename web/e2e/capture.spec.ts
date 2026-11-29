import { expect, test } from "@playwright/test";

import { repo, VIDEO } from "./global-setup";

/**
 * README animation: `CAPTURE=1 npm run e2e`, then `uv run python -m tests.ui_gif`. Frames go to
 * test-results/ui-gif/. Skipped otherwise.
 */
test.skip(!process.env.CAPTURE, "only when CAPTURE=1");

test("capture the README animation", async ({ page }) => {
  let n = 0;
  const shot = async (times = 1) => {
    for (let i = 0; i < times; i++) {
      await page.screenshot({ path: `test-results/ui-gif/${String(n++).padStart(3, "0")}.png` });
    }
  };
  await page.goto("/");
  await page.getByRole("form", { name: "Nouvelle séance" }).getByLabel("Lieu").fill("Stade");
  await page.getByRole("button", { name: "Créer la séance" }).click();
  await page.getByRole("radio", { name: "Blocs" }).click();
  for (let i = 0; i < 2; i++) await page.getByLabel("choisir des fichiers").setInputFiles(`${repo}/${VIDEO}`);
  await shot(3);
  await expect(page.getByText(/Analyse prête/)).toHaveCount(2, { timeout: 90_000 });
  await shot(4);
  await page.getByRole("link", { name: "Voir l'analyse" }).first().click();
  const player = page.getByLabel("Vidéo", { exact: true }).locator("video");
  await expect.poll(() => player.evaluate((v: HTMLVideoElement) => v.readyState)).toBeGreaterThan(1);
  await page.getByRole("region", { name: "Événements" }).getByRole("button", { name: "1er mouvement" }).click();
  await shot(3);
  for (let i = 0; i < 30; i++) {
    await page.getByRole("button", { name: "Image suivante" }).click();
    await page.waitForTimeout(40);
    await shot();
  }
  await page.mouse.wheel(0, 560);
  await page.waitForTimeout(300);
  await shot(8);
  await page.mouse.wheel(0, 700);
  await page.waitForTimeout(300);
  await shot(8);
  await page.goto("/compare?a=1&b=2");
  await expect(page.locator("video")).toHaveCount(2);
  await page.waitForTimeout(1000);
  for (let i = 0; i < 12; i++) {
    await page.getByRole("button", { name: "Image suivante" }).click();
    await page.waitForTimeout(60);
    await shot();
  }
  await shot(6);
});
