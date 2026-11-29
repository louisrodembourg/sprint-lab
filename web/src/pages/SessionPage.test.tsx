import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";

import type { SessionRead } from "../api/client";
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
    withSession(EMPTY);
    let startType: FormDataEntryValue | null = null;
    server.use(
      http.post(url("/api/sessions/2/clips"), async ({ request }) => {
        const form = await request.formData();
        startType = form.get("start_type");
        return HttpResponse.json(clip(), { status: 201 });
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

    const stream = FakeEventSource.open("/api/clips/20/progress");
    act(() => {
      stream.emit("status", clip({ status: "running", step: "pose estimation" }));
    });
    expect(await screen.findByText("Détection du squelette…")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Supprimer start.mov" })).toBeDisabled();

    act(() => {
      stream.emit("status", clip({ status: "done", verdict: "inconclusive" }));
    });
    expect(await screen.findByText("Non concluant")).toBeInTheDocument();
    expect(await screen.findByText("La caméra a bougé")).toBeInTheDocument();
    expect(stream.closed).toBe(true);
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
      "Échec de l'envoi de big.mov : video larger than 1024 MB",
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
    expect(await screen.findByText("RuntimeError: weights download failed")).toBeInTheDocument();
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
      FakeEventSource.open("/api/clips/20/progress").emit("status", session.clips[0]);
    });
    expect(await screen.findByText("Analyse prête")).toBeInTheDocument();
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
});
