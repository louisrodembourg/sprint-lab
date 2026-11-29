import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { delay, http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";

import { keys } from "../api/queries";
import { renderApp } from "../test/render";
import { server, url } from "../test/server";

describe("sessions page", () => {
  it("lists the sessions of the API with their clip states", async () => {
    renderApp();
    const card = (await screen.findByText("Stade Charléty")).closest("li");
    expect(card).not.toBeNull();
    const c = within(card as HTMLElement);
    expect(c.getByRole("heading", { name: /29 novembre 2026/i })).toBeInTheDocument();
    expect(c.getByText("2 départs")).toBeInTheDocument();
    expect(c.getByText("Terminé")).toBeInTheDocument();
    expect(c.getByText("Analyse")).toBeInTheDocument();
  });

  it("shows an empty state", async () => {
    server.use(http.get(url("/api/sessions"), () => HttpResponse.json([])));
    renderApp();
    expect(await screen.findByText("Aucune séance pour l'instant.")).toBeInTheDocument();
  });

  it("explains how to start the server when the API is down, and retries", async () => {
    server.use(
      http.get(url("/api/sessions"), () => new HttpResponse(null, { status: 502 }), { once: true }),
      http.get(url("/api/health"), () => HttpResponse.error()),
    );
    renderApp();
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Serveur d'analyse injoignable");
    expect(alert).toHaveTextContent("uv run sprintlab serve");
    expect(await screen.findByTitle("Serveur d'analyse injoignable")).toBeInTheDocument();
    server.use(
      http.get(url("/api/sessions"), async () => {
        await delay(50);
        return HttpResponse.json([]);
      }),
    );
    await userEvent.click(within(alert).getByRole("button", { name: "Réessayer" }));
    // Nothing loaded yet: the retry is shown as loading again (no button to click twice).
    expect(await screen.findByText("Chargement des séances…")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(await screen.findByText("Aucune séance pour l'instant.")).toBeInTheDocument();
  });

  it("shows the API's own message for a refused request", async () => {
    server.use(
      http.get(url("/api/sessions"), () =>
        HttpResponse.json({ detail: "bad request" }, { status: 400 }),
      ),
    );
    renderApp();
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Le serveur a refusé la requête");
    expect(alert).toHaveTextContent("bad request");
    expect(alert).not.toHaveTextContent("injoignable");
  });

  it("keeps the loaded sessions when a refresh fails", async () => {
    const { client } = renderApp();
    await screen.findByText("Stade Charléty");
    server.use(http.get(url("/api/sessions"), () => HttpResponse.error()));
    await act(() => client.refetchQueries({ queryKey: keys.sessions }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("injoignable");
    expect(screen.getByText("Stade Charléty")).toBeInTheDocument();
    server.use(
      http.get(url("/api/sessions"), async () => {
        await delay(100);
        return HttpResponse.json([]);
      }),
    );
    await userEvent.click(within(alert).getByRole("button", { name: "Réessayer" }));
    expect(await within(alert).findByRole("button", { name: "Nouvelle tentative…" })).toBeDisabled();
    expect(await screen.findByText("Aucune séance pour l'instant.")).toBeInTheDocument();
  });

  it("has a not-found page", async () => {
    renderApp("/nowhere");
    expect(await screen.findByRole("heading", { name: "Page introuvable" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("link", { name: "Retour aux séances" }));
    expect(await screen.findByRole("heading", { name: "Séances" })).toBeInTheDocument();
  });
});
