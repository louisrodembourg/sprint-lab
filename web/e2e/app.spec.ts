import { expect, type Page, test } from "@playwright/test";

import { repo, VIDEO } from "./global-setup";

const video = `${repo}/${VIDEO}`;

async function uploadStart(page: Page, startType: "Blocs" | "Trois appuis") {
  await page.getByRole("radio", { name: startType }).click();
  await page.getByLabel("choisir des fichiers").setInputFiles(video);
}

test("a session from upload to analysis and comparison", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("status")).toHaveAttribute("title", "Serveur d'analyse connecté");

  // New session.
  const form = page.getByRole("form", { name: "Nouvelle séance" });
  await form.getByLabel("Date").fill("2026-11-29");
  await form.getByLabel("Lieu").fill("Piste E2E");
  await form.getByRole("button", { name: "Créer la séance" }).click();
  await expect(page.getByRole("heading", { name: /29 novembre 2026/ })).toBeVisible();

  // Two block starts, analysed live.
  await uploadStart(page, "Blocs");
  await uploadStart(page, "Blocs");
  const clips = page.getByRole("region", { name: "Départs" });
  await expect(clips.getByText(/Analyse prête/)).toHaveCount(2, { timeout: 90_000 });
  await page.screenshot({ path: "test-results/ui-session.png" });

  // Analysis page: skeleton player, events, curves, advice, measurements.
  await clips.getByRole("link", { name: "Voir l'analyse" }).first().click();
  await expect(page.getByRole("heading", { name: "start.mp4" })).toBeVisible();
  const player = page.getByLabel("Vidéo", { exact: true }).locator("video");
  await expect.poll(() => player.evaluate((v: HTMLVideoElement) => v.readyState)).toBeGreaterThan(1);
  await page.getByRole("region", { name: "Événements" }).getByRole("button", { name: "Sortie des blocs" }).click();
  await expect(page.getByText(/image \d+ · 0,9\d\d s/)).toBeVisible();
  await page.getByRole("button", { name: "Image suivante" }).click();
  await expect(page.getByRole("region", { name: "Conseils prioritaires" }).getByRole("article").first()).toBeVisible();
  await expect(page.getByRole("table")).toContainText("Position de départ");
  // The skeleton is drawn: the overlay canvas has opaque pixels.
  const drawn = await page.locator("canvas").first().evaluate((c: HTMLCanvasElement) => {
    const data = c.getContext("2d")?.getImageData(0, 0, c.width, c.height).data ?? [];
    let n = 0;
    for (let i = 3; i < data.length; i += 4) if ((data[i] ?? 0) > 0) n++;
    return n;
  });
  expect(drawn).toBeGreaterThan(100);
  await page.screenshot({ path: "test-results/ui-analysis.png", fullPage: true });

  // English.
  await page.getByRole("radio", { name: "EN" }).click();
  await expect(page.getByRole("heading", { name: "Priority advice" })).toBeVisible();
  await page.getByRole("radio", { name: "FR" }).click();

  // Compare the two starts.
  await page.getByRole("link", { name: "Comparer avec un autre départ" }).click();
  const pickB = page.getByLabel("Départ B");
  const second = await pickB.locator("option").nth(2).getAttribute("value");
  await pickB.selectOption(second ?? "");
  await expect(page.getByText(/Vidéos calées sur 11 événements communs/)).toBeVisible();
  await expect(page.locator("video")).toHaveCount(2);
  for (const v of await page.locator("video").all()) {
    await expect.poll(() => v.evaluate((e: HTMLVideoElement) => e.readyState)).toBeGreaterThan(1);
  }
  await page.getByRole("button", { name: "Image suivante" }).click();
  await expect(page.getByText(/A : image \d+ · B : image \d+/)).toBeVisible();
  await expect(page.getByRole("img", { name: "Courbe normalisée par phase" })).toBeVisible();
  await expect(page.getByRole("table")).toContainText("Écart B − A");
  await page.screenshot({ path: "test-results/ui-compare.png", fullPage: true });
});

test("refuses a file that is not a video", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("form", { name: "Nouvelle séance" }).getByRole("button", { name: "Créer la séance" }).click();
  await page.getByLabel("choisir des fichiers").setInputFiles({
    name: "notes.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("not a video"),
  });
  await expect(page.getByRole("alert")).toContainText("notes.txt n'est pas une vidéo");
});
