import { act, fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";

import { frameAt, seekTime } from "../player/frames";
import { REPORT, serveAnalysis, TRACK } from "../test/analysis";
import { renderApp } from "../test/render";
import { CATALOG, DONE } from "../test/analysis";
import { clip, server, url } from "../test/server";

function video(): HTMLVideoElement {
  const element = document.querySelector("video");
  if (element === null) throw new Error("no video element");
  return element;
}

/** jsdom never decodes frames: tell the player a frame at `t` is on screen. */
function show(t: number) {
  act(() => {
    video().currentTime = t;
    video().dispatchEvent(new Event("seeked"));
  });
}

describe("analysis page", () => {
  it("shows verdict, top advice, every measurement with its elite reference and the quality", async () => {
    serveAnalysis();
    renderApp("/clips/1");
    expect(await screen.findByRole("heading", { name: "synthetic-start.mp4" })).toBeInTheDocument();
    expect(screen.getByText("Analyse prête")).toBeInTheDocument();

    const advice = screen.getByRole("region", { name: "Conseils prioritaires" });
    const first = REPORT.advice?.[0];
    expect(first).toBeDefined();
    expect(await within(advice).findByText(first?.cue.cue_fr ?? "")).toBeInTheDocument();
    expect(within(advice).getAllByRole("article")).toHaveLength((REPORT.advice ?? []).length);
    expect(within(advice).getByText(`${String((REPORT.advice ?? []).length - 3)} autres écarts significatifs`)).toBeInTheDocument();
    expect(within(advice).getAllByText(/min\(\|z\|, 3\) × importance × confiance = 3,00 × /).length).toBeGreaterThan(0);

    const table = screen.getByRole("table");
    expect(within(table).getByText("Angle du genou avant en position « prêts »")).toBeInTheDocument();
    const row = within(table).getByText("Angle du genou avant en position « prêts »").closest("tr");
    expect(row).toHaveTextContent("103,5°");
    expect(row).toHaveTextContent("93,0° ± 5,0°");
    expect(row).toHaveTextContent("z = +2,1");
    expect(within(table).getByText("Position de départ")).toBeInTheDocument();

    const quality = screen.getByRole("region", { name: "Qualité de la mesure" });
    expect(within(quality).getByText("Netteté")).toBeInTheDocument();
    expect(within(quality).getByText("Avertissement de détection des événements")).toBeInTheDocument();
  });

  it("puts the video on an event, a frame, or a moment of the curves", async () => {
    serveAnalysis();
    renderApp("/clips/1");
    await screen.findByRole("heading", { name: "synthetic-start.mp4" });
    const timeline = screen.getByRole("region", { name: "Événements" });
    await userEvent.click(within(timeline).getByRole("button", { name: "1er mouvement" }));
    expect(video().currentTime).toBeCloseTo(seekTime(TRACK.t, frameAt(TRACK.t, 0.6)), 6);
    show(video().currentTime);
    expect(screen.getByText(/image 36 · 0,600 s/)).toBeInTheDocument();

    fireEvent.keyDown(screen.getByLabelText("Vidéo"), { key: "ArrowRight" });
    expect(frameAt(TRACK.t, video().currentTime)).toBe(37);
    await userEvent.click(screen.getByRole("button", { name: "Image précédente" }));
    expect(frameAt(TRACK.t, video().currentTime)).toBe(36);

    await userEvent.click(within(timeline).getByRole("button", { name: "Appui 1 (droit)" }));
    expect(frameAt(TRACK.t, video().currentTime)).toBe(frameAt(TRACK.t, 1.04261));

    await userEvent.click(screen.getByRole("button", { name: "Lecture" }));
    expect(screen.getByRole("button", { name: "Pause" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("radio", { name: "×1" }));
    expect(video().playbackRate).toBe(1);

    const chart = screen.getByRole("img", { name: "Angles au cours du départ" });
    chart.getBoundingClientRect = () => ({ left: 0, width: 760, top: 0, height: 280 }) as DOMRect;
    fireEvent.mouseMove(chart, { clientX: 44 + 702 / 2 });
    expect(screen.getByRole("tooltip")).toHaveTextContent(/1,033 s.*Angle du buste.*°/);
    fireEvent.click(chart, { clientX: 44 });
    expect(frameAt(TRACK.t, video().currentTime)).toBe(0);
    expect(video().paused).toBe(true);
  });

  it("speaks English and has no advice for an inconclusive start", async () => {
    serveAnalysis({
      ...REPORT,
      verdict: "inconclusive",
      reasons: [{ code: "camera_moved", fr: "La caméra a bougé", en: "The camera moved", detail: "" }],
    });
    renderApp("/clips/1");
    await userEvent.click(await screen.findByRole("radio", { name: "EN" }));
    expect(await screen.findByText("Inconclusive")).toBeInTheDocument();
    expect(screen.getAllByText("The camera moved").length).toBeGreaterThan(0);
    expect(screen.queryByRole("region", { name: "Priority advice" })).toBeNull();
    expect(screen.getByRole("table")).toHaveTextContent("103.5°");
  });

  it("explains a clip that is missing or not analysed yet", async () => {
    server.use(
      http.get(url("/api/clips/1"), () => HttpResponse.json(clip({ id: 1, status: "running" }))),
      http.get(url("/api/clips/9"), () => HttpResponse.json({ detail: "clip 9 not found" }, { status: 404 })),
    );
    renderApp("/clips/1");
    expect(await screen.findByRole("alert")).toHaveTextContent("pas encore terminée");
    renderApp("/clips/9");
    expect(await screen.findByText("Ce départ n'existe pas (ou plus).")).toBeInTheDocument();
  });

  it("still works without the skeleton or the catalogue, and says so", async () => {
    serveAnalysis();
    server.use(
      http.get(url("/api/clips/1/keypoints"), () => HttpResponse.json({ detail: "no keypoints" }, { status: 404 })),
      http.get(url("/api/catalog"), () => new HttpResponse(null, { status: 500 })),
    );
    renderApp("/clips/1");
    expect(await screen.findByText("Squelette indisponible pour ce départ.")).toBeInTheDocument();
    expect(await screen.findByText(/Impossible de charger les noms/)).toBeInTheDocument();
    expect(screen.queryByRole("table")).toBeNull(); // no phase grouping without the catalogue
    act(() => {
      video().currentTime = 1.5;
      video().dispatchEvent(new Event("timeupdate"));
    });
    const cursor = screen.getByTestId("timeline-cursor");
    expect(cursor.style.left).not.toBe("0.000%");
    expect(CATALOG.length).toBeGreaterThan(0);
  });

  it("shows a crash, and a running clip once it finishes", async () => {
    let state = clip({ id: 1, status: "running" });
    serveAnalysis();
    server.use(http.get(url("/api/clips/1"), () => HttpResponse.json(state)));
    renderApp("/clips/1");
    expect(await screen.findByRole("alert")).toHaveTextContent("pas encore terminée");
    state = DONE;
    expect(
      await screen.findByRole("heading", { name: "synthetic-start.mp4" }, { timeout: 4000 }),
    ).toBeInTheDocument();
    server.use(
      http.get(url("/api/clips/2"), () =>
        HttpResponse.json(clip({ id: 2, status: "failed", error: "RuntimeError: boom" })),
      ),
    );
    renderApp("/clips/2");
    expect(await screen.findByText("L'analyse a planté : RuntimeError: boom")).toBeInTheDocument();
  });

  it("marks a measurement compared with the elite video library", async () => {
    serveAnalysis();
    server.use(
      http.get(url("/api/catalog"), () =>
        HttpResponse.json(
          CATALOG.map((e) => (e.metric_id === "set_front_knee_angle" ? { ...e, from_video: true } : e)),
        ),
      ),
    );
    renderApp("/clips/1");
    const table = await screen.findByRole("table");
    const row = within(table).getByText("Angle du genou avant en position « prêts »").closest("tr");
    expect(row).toHaveTextContent("référence vidéo (bibliothèque élite, fiabilité faible)");
  });
});

describe("calibration", () => {
  it("clicks the cones on the video and saves them for the session", async () => {
    serveAnalysis();
    let body: unknown;
    server.use(
      http.put(url("/api/sessions/2/calibration"), async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({
          scale: { m_per_px: 0.006, rel_uncertainty: 0.02, method: "cones", residual_m: null, detail: "" },
          reanalysed: [1],
        });
      }),
    );
    renderApp("/clips/1");
    await screen.findByRole("heading", { name: "synthetic-start.mp4" });
    const panel = screen.getByRole("region", { name: "Distances" });
    expect(within(panel).getByText("ratios seulement (pas d'étalonnage)")).toBeInTheDocument();
    await userEvent.click(within(panel).getByRole("button", { name: "Étalonner avec les cônes" }));
    expect(within(panel).getByText(/Clique sur le premier cône/)).toBeInTheDocument();

    // jsdom has no layout: the video box is 640 x 360 at the origin of the page.
    video().getBoundingClientRect = () => DOMRect.fromRect({ x: 0, y: 0, width: 640, height: 360 });
    const before = video().paused;
    fireEvent.click(video(), { clientX: 64, clientY: 300 });
    fireEvent.click(video(), { clientX: 576, clientY: 300 });
    expect(video().paused).toBe(before); // a click picks a cone, it does not play
    const [, second] = within(panel).getAllByRole("textbox", { name: /Distance du cône/ });
    const values = within(panel).getAllByRole<HTMLInputElement>("textbox", { name: /Distance du cône/ });
    expect(values.map((d) => d.value)).toEqual(["0", "2"]);
    if (second === undefined) throw new Error("second cone missing");
    await userEvent.clear(second);
    await userEvent.type(second, "10");
    await userEvent.type(within(panel).getByRole("textbox", { name: /Distance caméra/ }), "8");
    await userEvent.click(within(panel).getByRole("button", { name: "Enregistrer et réanalyser" }));

    const scaleX = TRACK.width / 640;
    const scaleY = TRACK.height / 360;
    await vi.waitFor(() => {
      expect(body).toEqual({
        cones: [
          { x: 64 * scaleX, y: 300 * scaleY, distance_m: 0 },
          { x: 576 * scaleX, y: 300 * scaleY, distance_m: 10 },
        ],
        camera_to_cones_m: 8,
        athlete_offset_m: 0.61,
      });
    });
  });

  it("refuses two cones at the same distance", async () => {
    serveAnalysis();
    renderApp("/clips/1");
    await screen.findByRole("heading", { name: "synthetic-start.mp4" });
    const panel = screen.getByRole("region", { name: "Distances" });
    await userEvent.click(within(panel).getByRole("button", { name: "Étalonner avec les cônes" }));
    video().getBoundingClientRect = () => DOMRect.fromRect({ x: 0, y: 0, width: 640, height: 360 });
    fireEvent.click(video(), { clientX: 10, clientY: 10 });
    fireEvent.click(video(), { clientX: 20, clientY: 10 });
    const [, second] = within(panel).getAllByRole("textbox", { name: /Distance du cône/ });
    if (second === undefined) throw new Error("second cone missing");
    await userEvent.clear(second);
    await userEvent.type(second, "0");
    expect(within(panel).getByText(/différente des autres/)).toBeInTheDocument();
    await userEvent.clear(second);
    await userEvent.type(second, "5");
    await userEvent.type(within(panel).getByRole("textbox", { name: /Distance caméra/ }), "8 m");
    expect(within(panel).getByText(/un nombre de mètres/)).toBeInTheDocument();
    expect(within(panel).getByRole("button", { name: "Enregistrer et réanalyser" })).toBeDisabled();
  });
});
