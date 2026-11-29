import i18next from "i18next";
import { initReactI18next } from "react-i18next";

import { en } from "./locales/en";
import { fr } from "./locales/fr";
import { readSetting, writeSetting } from "./storage";

export const LANGUAGES = ["fr", "en"] as const;
export type Language = (typeof LANGUAGES)[number];
const KEY = "sprintlab.lang";

export const resources = { fr: { translation: fr }, en: { translation: en } } as const;

declare module "i18next" {
  interface CustomTypeOptions {
    resources: { translation: typeof fr };
  }
}

/** The saved choice, French otherwise (the athletes using it train in France). */
export function initialLanguage(): Language {
  const saved = readSetting(KEY);
  return saved === "en" || saved === "fr" ? saved : "fr";
}

export function setLanguage(lang: Language): Promise<unknown> {
  writeSetting(KEY, lang);
  return i18next.changeLanguage(lang);
}

i18next.on("languageChanged", (lang) => {
  document.documentElement.lang = lang;
});

void i18next.use(initReactI18next).init({
  resources,
  lng: initialLanguage(),
  fallbackLng: "fr",
  initAsync: false, // resources are bundled: ready before the first render
  interpolation: { escapeValue: false }, // React already escapes
});
document.documentElement.lang = i18next.language;

export default i18next;
