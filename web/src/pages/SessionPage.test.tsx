import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";

import type { ClipRead, SessionRead } from "../api/client";
import { FakeEventSource } from "../test/eventSource";
import { renderApp } from "../test/render";
import { clip, server, url } from "../test/server";

const EMPTY: SessionRead = {
  id: 2,
  day: "2026-11-30",
  place: "Piste du Luc",
  notes: "vent de face",
  created_at: "2026-11-30T09:00:00Z",
  clips: [],
};

function withSession(session: SessionRead) {
  server.use(http.get(url(`/api/sessions/${session.id}`), () => HttpResponse.json(session)));
}

const video = (name = "start.mov") => new File(["fake video"], name, { type: "video/quicktime" });

describe("session page", () => {
  it("creates a session from the home page and opens it", async () => {
    let body: unknown;
    server.use(
      http.post(url("/api/sessions"), async ({ request }) => {
        body = await request.json();
        return HttpResponse.json(EMPTY, { status: 201 });
      }),
    );
    renderApp();
    const form = await screen.findByRole("form", { name: "Nouvelle séance" });
    const day = within(form).getByLabelText("Date");
    fireEvent.change(day, { target: { value: "2026-11-30" } });
    await userEvent.type(within(form).getByLabelText("Lieu"), "  Piste du Luc ");
    await userEvent.click(within(form).getByRole("button", { name: "Créer la séance" }));
    expect(await screen.findByRole("heading", { name: /30 novembre 2026/ })).toBeInTheDocument();
    expect(body).toEqual({ day: "2026-11-30", place: "Piste du Luc", notes: "" });
    expect(screen.getByText("vent de face")).toBeInTheDocument();
    expect(screen.getByText(/Aucun départ pour l'instant/)).toBeInTheDocument();
  });

  it("uploads a video, follows its analysis live and explains an inconclusive result", async () => {
    let session: SessionRead = EMPTY;
    server.use(http.get(url("/api/sessions/2"), () => HttpResponse.json(session)));
    const update = (c: ClipRead) => {
      session = { ...EMPTY, clips: [c] };
      return c;
    };
    let startType: FormDataEntryValue | null = null;
    server.use(
      http.post(url("/api/sessions/2/clips"), async ({ request }) => {
        const form = await request.formData();
        startType = form.get("start_type");
        return HttpResponse.json(update(clip()), { status: 201 });
      }),
      http.get(url("/api/clips/20/report"), () =>
        HttpResponse.json({
          verdict: "inconclusive",
          reasons: [
            { code: "camera_moved", fr: "La caméra a bougé", en: "The camera moved", detail: "" },
          ],
        }),
      ),
    );
    renderApp("/sessions/2");
    const input = await screen.findByLabelText("choisir des fichiers");
    await userEvent.upload(input, video());
    expect(await screen.findByText("start.mov")).toBeInTheDocument();
    expect(startType).toBe("three_point");
    expect(screen.getByText("En attente")).toBeInTheDocument();

    const stream = FakeEventSource.open("/api/sessions/2/progress");
    act(() => {
      stream.emit("clip", update(clip({ status: "running", step: "pose estimation" })));
    });
    expect(await screen.findByText("Détection du squelette…")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Supprimer start.mov" })).toBeDisabled();

    act(() => {
      stream.emit("clip", update(clip({ status: "done", verdict: "inconclusive" })));
      stream.emit("end", { id: 2 });
    });
    expect(await screen.findByText(/Non concluant/)).toBeInTheDocument();
    expect(await screen.findByText("La caméra a bougé")).toBeInTheDocument();
    expect(stream.closed).toBe(true);
    expect(FakeEventSource.instances).toHaveLength(1); // one stream for the whole session
    await userEvent.click(screen.getByRole("radio", { name: "EN" }));
    expect(await screen.findByText("The camera moved")).toBeInTheDocument();
  });

  it("remembers the start type and accepts dropped files", async () => {
    withSession(EMPTY);
    const sent: (FormDataEntryValue | null)[] = [];
    server.use(
      http.post(url("/api/sessions/2/clips"), async ({ request }) => {
        sent.push((await request.formData()).get("start_type"));
        return HttpResponse.json(clip({ start_type: "blocks" }), { status: 201 });
      }),
    );
    renderApp("/sessions/2");
    await userEvent.click(await screen.findByRole("radio", { name: "Blocs" }));
    expect(localStorage.getItem("sprintlab.startType")).toBe("blocks");
    fireEvent.drop(screen.getByTestId("dropzone"), { dataTransfer: { files: [video()] } });
    expect(await screen.findByText("start.mov")).toBeInTheDocument();
    expect(sent).toEqual(["blocks"]);
  });

  it("refuses non-video files without sending them and shows server refusals", async () => {
    withSession(EMPTY);
    server.use(
      http.post(url("/api/sessions/2/clips"), () =>
        HttpResponse.json({ detail: "video larger than 1024 MB" }, { status: 413 }),
      ),
    );
    renderApp("/sessions/2");
    const input = await screen.findByLabelText("choisir des fichiers");
    await userEvent.upload(input, new File(["x"], "notes.txt"), { applyAccept: false });
    expect(await screen.findByRole("alert")).toHaveTextContent("notes.txt n'est pas une vidéo");
    await userEvent.click(screen.getByRole("button", { name: "Fermer" }));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    await userEvent.upload(input, video("big.mov"));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Échec de l'envoi de big.mov : vidéo trop lourde",
    );
  });

  it("shows crashes and deletes a clip after confirmation", async () => {
    const failed = clip({ status: "failed", error: "RuntimeError: weights download failed" });
    let session: SessionRead = { ...EMPTY, clips: [failed] };
    server.use(
      http.get(url("/api/sessions/2"), () => HttpResponse.json(session)),
      http.delete(url("/api/clips/20"), () => {
        session = { ...EMPTY, clips: [] };
        return new HttpResponse(null, { status: 204 });
      }),
    );
    renderApp("/sessions/2");
    expect(
      await screen.findByText("L'analyse a planté : RuntimeError: weights download failed"),
    ).toBeInTheDocument();
    expect(FakeEventSource.instances).toHaveLength(0); // finished clips are not followed
    await userEvent.click(screen.getByRole("button", { name: "Supprimer start.mov" }));
    await userEvent.click(screen.getByRole("button", { name: "Annuler" }));
    await userEvent.click(screen.getByRole("button", { name: "Supprimer start.mov" }));
    await userEvent.click(screen.getByRole("button", { name: "Confirmer la suppression" }));
    expect(await screen.findByText(/Aucun départ pour l'instant/)).toBeInTheDocument();
  });

  it("deletes the session and goes back home, unless a clip is being analysed", async () => {
    let session: SessionRead = { ...EMPTY, clips: [clip({ status: "running", step: "events" })] };
    server.use(
      http.get(url("/api/sessions/2"), () => HttpResponse.json(session)),
      http.delete(url("/api/sessions/2"), () => new HttpResponse(null, { status: 204 })),
    );
    renderApp("/sessions/2");
    const del = await screen.findByRole("button", { name: "Supprimer la séance" });
    expect(del).toBeDisabled();
    expect(screen.getByText("Détection des appuis…")).toBeInTheDocument();
    session = { ...EMPTY, clips: [clip({ status: "done", verdict: "ok" })] };
    act(() => {
      FakeEventSource.open("/api/sessions/2/progress").emit("clip", session.clips[0]);
    });
    expect(await screen.findByText(/Analyse prête/)).toBeInTheDocument();
    await waitFor(() => {
      expect(del).toBeEnabled();
    });
    await userEvent.click(del);
    await userEvent.click(screen.getByRole("button", { name: "Confirmer la suppression" }));
    expect(await screen.findByRole("heading", { name: "Séances" })).toBeInTheDocument();
  });

  it("says when a session does not exist", async () => {
    server.use(
      http.get(url("/api/sessions/9"), () =>
        HttpResponse.json({ detail: "session 9 not found" }, { status: 404 }),
      ),
    );
    renderApp("/sessions/9");
    expect(await screen.findByRole("alert")).toHaveTextContent("Cette séance n'existe pas");
    renderApp("/sessions/abc");
    expect(await screen.findAllByRole("heading", { name: "Page introuvable" })).toHaveLength(1);
  });

  it("sends two videos at a time and keeps the session while they are sent", async () => {
    withSession(EMPTY);
    const release: (() => void)[] = [];
    let n = 20;
    server.use(
      http.post(url("/api/sessions/2/clips"), async ({ request }) => {
        const name = ((await request.formData()).get("file") as File).name;
        await new Promise<void>((r) => release.push(r));
        return HttpResponse.json(clip({ id: n++, filename: name }), { status: 201 });
      }),
    );
    renderApp("/sessions/2");
    const input = await screen.findByLabelText("choisir des fichiers");
    await userEvent.upload(input, [video("a.mov"), video("b.mov"), video("c.mov")]);
    await waitFor(() => {
      expect(release).toHaveLength(2);
    });
    expect(screen.getByText("En attente d'envoi")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Supprimer la séance" })).toBeDisabled();
    act(() => {
      release.shift()?.();
    });
    await waitFor(() => {
      expect(release).toHaveLength(2); // the third one started when a slot freed
    });
    act(() => {
      for (const r of release.splice(0)) r();
    });
    await waitFor(() => {
      expect(release).toHaveLength(0);
    });
    expect(await screen.findByText("c.mov")).toBeInTheDocument();
    expect(screen.queryByText(/Envoi|En attente d'envoi/)).not.toBeInTheDocument();
  });

  it("cancels a delete question when the clip becomes busy", async () => {
    withSession({ ...EMPTY, clips: [clip()] });
    renderApp("/sessions/2");
    await userEvent.click(await screen.findByRole("button", { name: "Supprimer start.mov" }));
    expect(screen.getByRole("button", { name: "Confirmer la suppression" })).toBeInTheDocument();
    act(() => {
      FakeEventSource.open("/api/sessions/2/progress").emit("clip", clip({ status: "running" }));
    });
    expect(await screen.findByRole("button", { name: "Supprimer start.mov" })).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Confirmer la suppression" })).toBeNull();
  });

  it("reopens the stream after the server closed it with an error", async () => {
    withSession({ ...EMPTY, clips: [clip()] });
    renderApp("/sessions/2");
    await screen.findByText("start.mov");
    const first = FakeEventSource.open("/api/sessions/2/progress");
    act(() => {
      first.readyState = FakeEventSource.CLOSED;
      first.emit("error");
    });
    await waitFor(
      () => {
        expect(FakeEventSource.instances.filter((s) => !s.closed)).toHaveLength(1);
      },
      { timeout: 5000 },
    );
    expect(FakeEventSource.open("/api/sessions/2/progress")).not.toBe(first);
  });
});

describe("session summary", () => {
  it("shows the athlete's own variability and the most typical start", async () => {
    const done = (id: number, name: string): ClipRead => ({
      ...clip(),
      id,
      session_id: 2,
      filename: name,
      start_type: "three_point",
      status: "done",
      verdict: "ok",
    });
    withSession({
      ...EMPTY,
      clips: [done(21, "start_1.mov"), done(22, "start_2.mov"), done(23, "start_3.mov")],
    });
    const metric = {
      metric_id: "contact_time_1",
      unit: "s",
      n: 3,
      mean: 0.2,
      sd: 0.01,
      cv: 0.05,
      minimal_difference: 0.0277,
      trend_per_start: 0.012,
      trend_p: 0.05,
      trend: true,
      values: [0.19, 0.2, 0.21],
    };
    const summary = {
      start_type: "three_point",
      starts: ["21", "22", "23"],
      left_out: [],
      typical_start: "22",
      note: "",
      metrics: [metric],
    };
    server.use(http.get(url("/api/sessions/2/summary"), () => HttpResponse.json([summary])));
    renderApp("/sessions/2");
    const section = await screen.findByRole("region", { name: "Régularité de la séance" });
    expect(within(section).getByText(/3 départs analysés/)).toBeInTheDocument();
    expect(within(section).getByText("0,028 s")).toBeInTheDocument();
    expect(within(section).getByText(/\+0,012 s par départ \(fatigue/)).toBeInTheDocument();
    expect(within(section).getByText(/représentatif : start_2\.mov/)).toBeInTheDocument();
    expect(within(section).getByRole("link", { name: "Le comparer" })).toHaveAttribute(
      "href",
      "/compare?a=22",
    );
  });
});
