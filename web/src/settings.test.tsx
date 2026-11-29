import { act, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { initialLanguage } from "./i18n";
import { en } from "./locales/en";
import { fr } from "./locales/fr";
import { renderApp } from "./test/render";
import { mockSystemDark } from "./test/setup";
import { applyTheme, savedTheme } from "./theme";

function keys(o: object, prefix = ""): string[] {
  return Object.entries(o).flatMap(([k, v]) =>
    typeof v === "string" ? [prefix + k] : keys(v as object, `${prefix}${k}.`),
  );
}

describe("language", () => {
  it("defaults to French and remembers the choice", async () => {
    expect(initialLanguage()).toBe("fr");
    renderApp();
    expect(await screen.findByRole("heading", { name: "Séances" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("radio", { name: "EN" }));
    expect(await screen.findByRole("heading", { name: "Sessions" })).toBeInTheDocument();
    expect(screen.getByText("2 starts")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /November 29, 2026/ })).toBeInTheDocument();
    expect(document.documentElement.lang).toBe("en");
    expect(localStorage.getItem("sprintlab.lang")).toBe("en");
    expect(initialLanguage()).toBe("en");
  });

  it("has the same keys in every language", () => {
    expect(keys(en).sort()).toEqual(keys(fr).sort());
  });
});

describe("theme", () => {
  it("follows the OS until a theme is chosen, then remembers it", async () => {
    mockSystemDark(true);
    renderApp();
    await screen.findByText("Stade Charléty");
    expect(document.documentElement).toHaveClass("dark");
    await userEvent.click(screen.getByRole("radio", { name: "Clair" }));
    expect(document.documentElement).not.toHaveClass("dark");
    expect(savedTheme()).toBe("light");
    await userEvent.click(screen.getByRole("radio", { name: "Sombre" }));
    expect(document.documentElement).toHaveClass("dark");
    expect(screen.getByRole("radio", { name: "Sombre" })).toHaveAttribute("aria-checked", "true");
  });

  it("ignores unknown saved values", () => {
    localStorage.setItem("sprintlab.theme", "neon");
    expect(savedTheme()).toBe("system");
    act(() => {
      applyTheme("system");
    });
    expect(document.documentElement).not.toHaveClass("dark");
  });
});
