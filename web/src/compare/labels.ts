import type { TFunction } from "i18next";

/** Short label of an anchor key: "1er mouvement", "P2" (touchdown 2), "D2" (toe-off 2). */
export function anchorLabel(key: string, t: TFunction): string {
  const step = /^(touchdown|toe_off)_(\d)$/.exec(key);
  if (step) {
    const [, name, n] = step;
    return t(name === "touchdown" ? "events.touchdownShort" : "events.toeOffShort", { step: n });
  }
  return t(`events.${key as "first_movement"}`);
}
