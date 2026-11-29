import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";

import { server, url } from "../test/server";
import { api, ApiError, isClientError, unwrap } from "./client";

describe("unwrap", () => {
  it("accepts an empty 204 answer", async () => {
    server.use(http.delete(url("/api/clips/3"), () => new HttpResponse(null, { status: 204 })));
    const call = api.DELETE("/api/clips/{clip_id}", { params: { path: { clip_id: 3 } } });
    await expect(unwrap(call)).resolves.toBeUndefined();
  });

  it("carries FastAPI's detail and status", async () => {
    server.use(
      http.delete(url("/api/clips/3"), () =>
        HttpResponse.json({ detail: "the clip is being uploaded or analysed" }, { status: 409 }),
      ),
    );
    const error: unknown = await unwrap(
      api.DELETE("/api/clips/{clip_id}", { params: { path: { clip_id: 3 } } }),
    ).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(isClientError(error)).toBe(true);
    expect((error as ApiError).message).toBe("the clip is being uploaded or analysed");
  });

  it("falls back to the HTTP status for a server failure without detail", async () => {
    server.use(http.get(url("/api/health"), () => new HttpResponse("boom", { status: 500 })));
    const error: unknown = await unwrap(api.GET("/api/health")).catch((e: unknown) => e);
    expect(isClientError(error)).toBe(false);
    expect((error as ApiError).message).toBe("HTTP 500");
  });
});
