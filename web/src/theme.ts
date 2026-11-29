import { useCallback, useEffect, useState } from "react";

import { readSetting, writeSetting } from "./storage";

export const THEMES = ["system", "light", "dark"] as const;
export type Theme = (typeof THEMES)[number];
const KEY = "sprintlab.theme"; // also read by the inline script in index.html
const DARK_QUERY = "(prefers-color-scheme: dark)";

export function savedTheme(): Theme {
  const saved = readSetting(KEY);
  return saved === "light" || saved === "dark" ? saved : "system";
}

export function isDark(theme: Theme): boolean {
  return theme === "dark" || (theme === "system" && matchMedia(DARK_QUERY).matches);
}

export function applyTheme(theme: Theme): void {
  document.documentElement.classList.toggle("dark", isDark(theme));
}

/** The chosen theme, saved, and kept in sync with the OS setting while it is "system". */
export function useTheme(): [Theme, (theme: Theme) => void] {
  const [theme, setThemeState] = useState<Theme>(savedTheme);

  useEffect(() => {
    applyTheme(theme);
    if (theme !== "system") return;
    const query = matchMedia(DARK_QUERY);
    const follow = () => {
      applyTheme("system");
    };
    query.addEventListener("change", follow);
    return () => {
      query.removeEventListener("change", follow);
    };
  }, [theme]);

  const setTheme = useCallback((next: Theme) => {
    writeSetting(KEY, next);
    setThemeState(next);
  }, []);

  return [theme, setTheme];
}
