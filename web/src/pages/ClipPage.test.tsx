import { act, fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";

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

  it("flags advice ranked against a reference from another start and shows its weight", async () => {
    const [first, ...others] = REPORT.advice ?? [];
    if (first === undefined) throw new Error("the fixture has advice");
    const borrowed = { ...first, transfer_weight: 0.5, priority: first.priority * 0.5 };
    serveAnalysis({ ...REPORT, advice: [borrowed, ...others] });
    renderApp("/clips/1");
    const region = await screen.findByRole("region", { name: "Conseils prioritaires" });
    const card = (await within(region).findByText(borrowed.cue.cue_fr)).closest("article");
    if (card === null) throw new Error("no advice card");
    expect(within(card).getByText("référence d'un autre type de départ")).toBeInTheDocument();
    expect(card).toHaveTextContent(/× poids autre départ = 3,00 × .* × 0,50 =/);
    expect(within(region).getAllByText("référence d'un autre type de départ")).toHaveLength(1);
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

  it("says when the camera motion was corrected", async () => {
    serveAnalysis({
      ...REPORT,
      camera: {
        frames: 126,
        measured_share: 1,
        drift_px: 285,
        drift_h: 0.32,
        t_start: 0,
        t_end: 2,
        rotation_deg: 2.2,
        scale_change: 0.02,
        residual_px: 4.4,
        precision_px: 0.22,
        precision_h: 0.0003,
        stabilised: true,
      },
    });
    renderApp("/clips/1");
    expect(await screen.findByText(/Caméra en mouvement/)).toHaveTextContent(
      "Caméra en mouvement : dérive 32,0 % de la taille du corps — corrigée par stabilisation (rotation jusqu'à 2,2°)",
    );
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
