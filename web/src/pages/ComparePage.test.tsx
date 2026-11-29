import { act, fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";

import type { Report, SessionRead } from "../api/client";
import { commonAnchors, mapTime, anchorsOf } from "../compare/sync";
import { frameAt } from "../player/frames";
import { CATALOG, DONE, REPORT, TRACK } from "../test/analysis";
import { renderApp } from "../test/render";
import { clip, server, url } from "../test/server";

/** B: the same start 0.5 s later, with a block phase 20 % slower and a different knee angle. */
const shift = (t: number) => (t <= 0.6 ? t + 0.5 : 1.1 + (t - 0.6) * 1.2);
const B: Report = {
  ...REPORT,
  events: REPORT.events && {
    ...REPORT.events,
    events: REPORT.events.events.map((e) => ({ ...e, t: shift(e.t) })),
  },
  metrics: (REPORT.metrics ?? []).map((m) =>
    m.metric_id === "set_front_knee_angle" ? { ...m, value: 95.5 } : m,
  ),
};
const SECOND = clip({ id: 3, session_id: 2, filename: "second.mov", start_type: "blocks", status: "done", verdict: "ok" });
const SESSION: SessionRead = {
  id: 2,
  day: "2026-11-30",
  place: "",
  notes: "",
  created_at: "2026-11-30T09:00:00Z",
  clips: [DONE, SECOND, clip({ id: 4, session_id: 2, filename: "late.mov", status: "running" })],
};

function serve() {
  server.use(
    http.get(url("/api/sessions"), () => HttpResponse.json([SESSION])),
    http.get(url("/api/clips/1"), () => HttpResponse.json(DONE)),
    http.get(url("/api/clips/3"), () => HttpResponse.json(SECOND)),
    http.get(url("/api/clips/1/report"), () => HttpResponse.json(REPORT)),
    http.get(url("/api/clips/3/report"), () => HttpResponse.json(B)),
    http.get(url("/api/clips/:id/keypoints"), () => HttpResponse.json(TRACK)),
    http.get(url("/api/catalog"), () => HttpResponse.json(CATALOG)),
  );
}

const videos = () => Array.from(document.querySelectorAll("video"));

describe("compare page", () => {
  it("lines two starts up on their shared events and shows the differences", async () => {
    serve();
    renderApp("/compare?a=1");
    const pickB = await screen.findByLabelText("Départ B");
    await within(pickB).findByRole("option", { name: /second\.mov/ });
    expect(within(pickB).queryByText(/late\.mov/)).toBeNull(); // only analysed starts
    await userEvent.selectOptions(pickB, "3");
    expect(await screen.findByText(/Vidéos calées sur 11 événements communs \(1er mouvement/)).toBeInTheDocument();

    // B follows A frame by frame, mapped between events.
    const [a, b] = videos();
    expect(a).toBeDefined();
    act(() => {
      if (!a) return;
      a.currentTime = 0.8;
      a.dispatchEvent(new Event("seeked"));
    });
    const pairs = commonAnchors(anchorsOf(REPORT.events), anchorsOf(B.events));
    expect(frameAt(TRACK.t, b?.currentTime ?? -1)).toBe(frameAt(TRACK.t, mapTime(pairs, 0.8)));
    expect(frameAt(TRACK.t, b?.currentTime ?? -1)).toBe(frameAt(TRACK.t, shift(0.8)));
    expect(screen.getByTestId("phase-cursor")).toBeInTheDocument();

    const table = await screen.findByRole("table");
    const row = within(table).getByText("Angle du genou avant en position « prêts »").closest("tr");
    expect(row).toHaveTextContent("103,5°");
    expect(row).toHaveTextContent("95,5°");
    expect(row).toHaveTextContent("-8,0°");

    await userEvent.click(screen.getByRole("radio", { name: "Superposition" }));
    fireEvent.change(screen.getByLabelText("Opacité de B"), { target: { value: "30" } });
    expect(screen.getByTestId("overlay-b").style.opacity).toBe("0.3");
    // Switching mode keeps the same videos, so B's frame counter keeps following.
    const [a2, b2] = videos();
    expect(a2).toBe(a);
    expect(b2).toBe(b);
    act(() => {
      if (!a || !b) return;
      a.currentTime = 1.2;
      a.dispatchEvent(new Event("seeked"));
      b.dispatchEvent(new Event("seeked"));
    });
    const expected = TRACK.frame[frameAt(TRACK.t, shift(1.2))];
    expect(screen.getByText(new RegExp(`B : image ${String(expected)}$`))).toBeInTheDocument();
    // Arrow keys on a control belong to the control, not to frame stepping.
    const before = a?.currentTime;
    fireEvent.keyDown(screen.getByLabelText("Opacité de B"), { key: "ArrowRight" });
    expect(a?.currentTime).toBe(before);
    fireEvent.keyDown(screen.getByLabelText("Vidéo"), { key: "ArrowRight" });
    expect(frameAt(TRACK.t, a?.currentTime ?? 0)).toBe(frameAt(TRACK.t, 1.2) + 1);
  });

  it("does not say which start is closer to the elite across start types", async () => {
    serve();
    server.use(
      http.get(url("/api/clips/3"), () => HttpResponse.json({ ...SECOND, start_type: "three_point" })),
    );
    renderApp("/compare?a=1&b=3");
    expect(await screen.findByText(/Types de départ différents/)).toBeInTheDocument();
    const row = within(await screen.findByRole("table"))
      .getByText("Angle du genou avant en position « prêts »")
      .closest("tr");
    expect(row?.lastElementChild).toHaveTextContent("–");
  });

  it("says when a chosen start is not analysed", async () => {
    serve();
    server.use(http.get(url("/api/clips/4"), () => HttpResponse.json(SESSION.clips[2])));
    renderApp("/compare?a=4&b=3");
    expect(await screen.findByRole("alert")).toHaveTextContent("A : ce départ n'est pas encore analysé.");
  });
});
