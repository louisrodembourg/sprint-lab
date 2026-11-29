import createClient from "openapi-fetch";

import type { components, paths } from "./schema";

export type Schemas = components["schemas"];
export type SessionRead = Schemas["SessionRead"];
export type ClipRead = Schemas["ClipRead"];
export type ClipStatus = ClipRead["status"];

/** Same origin: the Vite dev server forwards /api to FastAPI, production serves both. */
export const api = createClient<paths>({
  baseUrl: globalThis.location.origin,
  // Resolved on each call so test interceptors (MSW) installed after import are used.
  fetch: (request) => globalThis.fetch(request),
});

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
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

/** The response data, or an ApiError carrying FastAPI's `detail` message. */
export async function unwrap<T>(call: Promise<Result<T>>): Promise<T> {
  const { data, error, response } = await call;
  if (error !== undefined || data === undefined) {
    throw new ApiError(response.status, detail(error) ?? `HTTP ${response.status}`);
  }
  return data;
}
