import createClient from "openapi-fetch";

import type { Readable } from "openapi-typescript-helpers";

import type { components, paths } from "./schema";

/** Schemas as openapi-fetch returns them (`Readable`: tuples become arrays). */
export type Schemas = { [K in keyof components["schemas"]]: Readable<components["schemas"][K]> };
export type SessionRead = Schemas["SessionRead"];
export type ClipRead = Schemas["ClipRead"];
export type ClipStatus = ClipRead["status"];
export type Report = Schemas["Report"];
export type PoseTrack = Schemas["PoseTrack"];
export type StartEvents = Schemas["StartEvents"];
export type CatalogEntry = Schemas["CatalogEntry"];

/** Same origin: the Vite dev and preview servers forward /api to FastAPI (`sprintlab serve`). */
export const api = createClient<paths>({
  baseUrl: globalThis.location.origin,
  // Resolved on each call so test interceptors (MSW) installed after import are used.
  fetch: (request) => globalThis.fetch(request),
});

/** A failed call: `status` 0 for a network failure, `detail` is FastAPI's message (English). */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly detail?: string,
  ) {
    super(detail ?? (status === 0 ? "network error" : `HTTP ${status}`));
    this.name = "ApiError";
  }
}

interface Result<T> {
  data?: T;
  error?: unknown;
  response: Response;
}

function detail(error: unknown): string | undefined {
  if (typeof error === "object" && error !== null && "detail" in error) {
    const { detail } = error;
    if (typeof detail === "string") return detail;
  }
  return undefined;
}

/** The response data (``undefined`` for a 204), or an ApiError carrying FastAPI's `detail`. */
export async function unwrap<T>(call: Promise<Result<T>>): Promise<T> {
  const { data, error, response } = await call;
  if (!response.ok || error !== undefined) {
    throw new ApiError(response.status, detail(error));
  }
  return data as T;
}

/** The server answered with a refusal (4xx), as opposed to being down or failing (network, 5xx). */
export function isClientError(error: unknown): error is ApiError {
  return error instanceof ApiError && error.status >= 400 && error.status < 500;
}

/** Retry outages a couple of times, never refusals (a 404 is not going to change). */
export function shouldRetry(failures: number, error: unknown): boolean {
  return !isClientError(error) && failures < 2;
}
