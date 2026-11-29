import { NavLink, Outlet } from "react-router";
import { useTranslation } from "react-i18next";

import { LANGUAGES, setLanguage, type Language } from "../i18n";
import { THEMES, useTheme } from "../theme";
import { ApiStatus } from "./ApiStatus";
import { Segmented } from "./Segmented";

function Brand() {
  const { t } = useTranslation();
  return (
    <NavLink to="/" className="flex items-center gap-2.5">
      <svg viewBox="0 0 32 32" className="size-7" aria-hidden>
        <rect width="32" height="32" rx="7" className="fill-track-600" />
        <path
          d="M7 23h18M7 17h18M7 11h18"
          stroke="white"
          strokeWidth="2.5"
          strokeLinecap="round"
          opacity=".9"
        />
      </svg>
      <span className="leading-tight">
        <span className="block font-semibold tracking-tight">{t("app.title")}</span>
        <span className="hidden text-xs text-stone-500 sm:block dark:text-stone-400">
          {t("app.tagline")}
        </span>
      </span>
    </NavLink>
  );
}

export function Layout() {
  const { t, i18n } = useTranslation();
  const [theme, setTheme] = useTheme();
  const languages = LANGUAGES.map((l) => ({ value: l, label: l.toUpperCase() }));
  const themes = THEMES.map((th) => ({ value: th, label: t(`settings.themes.${th}`) }));

  return (
    <div className="flex min-h-dvh flex-col">
      <header className="border-b border-stone-200 bg-white/80 backdrop-blur dark:border-stone-800 dark:bg-stone-900/60">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center gap-x-6 gap-y-3 px-4 py-3">
          <Brand />
          <nav aria-label={t("nav.main")} className="flex gap-4 text-sm">
            <NavLink
              to="/"
              end
              className={({ isActive }) =>
                isActive
                  ? "font-medium text-track-700 dark:text-track-500"
                  : "text-stone-600 hover:text-stone-900 dark:text-stone-400 dark:hover:text-stone-100"
              }
            >
              {t("nav.sessions")}
            </NavLink>
            <NavLink
              to="/compare"
              className={({ isActive }) =>
                isActive
                  ? "font-medium text-track-700 dark:text-track-500"
                  : "text-stone-600 hover:text-stone-900 dark:text-stone-400 dark:hover:text-stone-100"
              }
            >
              {t("compare.nav")}
            </NavLink>
          </nav>
          <div className="ml-auto flex items-center gap-3">
            <ApiStatus />
            <Segmented
              label={t("settings.language")}
              value={i18n.language as Language}
              options={languages}
              onChange={(lang) => void setLanguage(lang)}
            />
            <Segmented
              label={t("settings.theme")}
              value={theme}
              options={themes}
              onChange={setTheme}
            />
          </div>
        </div>
      </header>
      <main className="mx-auto w-full max-w-5xl flex-1 px-4 py-8">
        <Outlet />
      </main>
      <footer className="mx-auto w-full max-w-5xl px-4 py-6 text-xs text-stone-500 dark:text-stone-400">
        {t("app.disclaimer")}
      </footer>
    </div>
  );
}
