import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";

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
    expect(alert).toHaveTextContent("uv run sprintlab serve");
    expect(await screen.findByTitle("Serveur d'analyse injoignable")).toBeInTheDocument();
    await userEvent.click(within(alert).getByRole("button", { name: "Réessayer" }));
    expect(await screen.findByText("Stade Charléty")).toBeInTheDocument();
  });

  it("shows the API's own message for a client error", async () => {
    server.use(
      http.get(url("/api/sessions"), () =>
        HttpResponse.json({ detail: "bad request" }, { status: 400 }),
      ),
    );
    renderApp();
    expect(await screen.findByRole("alert")).toHaveTextContent("bad request");
  });

  it("has a not-found page", async () => {
    renderApp("/nowhere");
    expect(await screen.findByRole("heading", { name: "Page introuvable" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("link", { name: "Retour aux séances" }));
    expect(await screen.findByRole("heading", { name: "Séances" })).toBeInTheDocument();
  });
});
