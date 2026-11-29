import type { TFunction } from "i18next";

import { ApiError } from "./api/client";

/** A failure in the UI language: known statuses are translated, otherwise the server's detail. */
export function errorText(error: unknown, t: TFunction): string {
  if (!(error instanceof ApiError)) return t("errors.unexpected");
  switch (error.status) {
    case 0:
      return t("errors.network");
    case 409:
      return t("errors.busy");
    case 413:
      return t("errors.tooLarge");
    case 415:
      return t("errors.badType");
    default:
      return error.detail ?? t("errors.http", { status: error.status });
  }
}
