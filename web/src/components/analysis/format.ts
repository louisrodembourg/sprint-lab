import type { TFunction } from "i18next";

import type { Schemas } from "../../api/client";

type Unit = Schemas["MetricValue"]["unit"];

const DECIMALS: Record<string, number> = { deg: 1, s: 3, m: 2, "m/s": 2, ratio: 2 };

/** "103.5°", "0.387 s", "0.42" in the UI language's number format. */
export function formatValue(
  value: number,
  unit: Unit,
  lang: string,
  t: TFunction,
  signed = false,
): string {
  const digits = DECIMALS[unit] ?? 2;
  const n = new Intl.NumberFormat(lang, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
    signDisplay: signed ? "exceptZero" : "auto",
  }).format(value);
  const symbol = t(`units.${unit as "deg"}`);
  return unit === "deg" || symbol === "" ? `${n}${symbol}` : `${n} ${symbol}`;
}

/** A plain number in the UI language ("2,1" in French), optionally signed. */
export function formatNumber(value: number, digits: number, lang: string, signed = false): string {
  return new Intl.NumberFormat(lang, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
    signDisplay: signed ? "exceptZero" : "auto",
  }).format(value);
}
