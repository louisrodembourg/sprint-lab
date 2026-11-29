import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";

import { server, url } from "../test/server";
import i18n from "../i18n";
import { errorText } from "../errors";
import { api, ApiError, isClientError, shouldRetry, unwrap } from "./client";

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

describe("errors", () => {
  it("retries outages, not refusals", () => {
    expect(shouldRetry(0, new ApiError(0))).toBe(true);
    expect(shouldRetry(0, new ApiError(503))).toBe(true);
    expect(shouldRetry(2, new ApiError(503))).toBe(false);
    expect(shouldRetry(0, new ApiError(404, "session 9 not found"))).toBe(false);
  });

  it("speaks the UI language for known failures", () => {
    const t = i18n.t.bind(i18n);
    expect(errorText(new ApiError(0), t)).toBe("le serveur d'analyse ne répond pas");
    expect(errorText(new ApiError(409, "the clip is being uploaded"), t)).toBe(
      "un envoi ou une analyse est en cours",
    );
    expect(errorText(new ApiError(415), t)).toBe("ce n'est pas une vidéo MP4 ou MOV");
    expect(errorText(new ApiError(422, "empty file"), t)).toBe("empty file");
    expect(errorText(new ApiError(500), t)).toBe("erreur du serveur (500)");
    expect(errorText(new Error("x"), t)).toBe("erreur inattendue");
  });
});
