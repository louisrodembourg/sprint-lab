import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";

import { server, url } from "../test/server";
import { ApiError } from "./client";
import { isVideo, uploadClip } from "./upload";

const file = new File(["v"], "a.MOV");

describe("uploadClip", () => {
  it("knows the video extensions of the API, any case", () => {
    expect([isVideo("a.MOV"), isVideo("b.mp4"), isVideo("c.m4v"), isVideo("d.avi")]).toEqual([
      true,
      true,
      true,
      false,
    ]);
  });

  it("reports a network failure and a non-JSON error page", async () => {
    server.use(http.post(url("/api/sessions/1/clips"), () => HttpResponse.error()));
    await expect(uploadClip(1, file, "blocks", () => undefined)).rejects.toEqual(new ApiError(0));
    server.use(
      http.post(url("/api/sessions/1/clips"), () => new HttpResponse("<html>", { status: 502 })),
    );
    await expect(uploadClip(1, file, "blocks", () => undefined)).rejects.toMatchObject({
      status: 502,
      message: "HTTP 502",
    });
  });

  it("rejects a success answer without the clip", async () => {
    server.use(http.post(url("/api/sessions/1/clips"), () => new HttpResponse("", { status: 201 })));
    await expect(uploadClip(1, file, "blocks", () => undefined)).rejects.toMatchObject({
      status: 201,
    });
  });

  it("can be cancelled", async () => {
    server.use(
      http.post(url("/api/sessions/1/clips"), async () => {
        await new Promise((r) => setTimeout(r, 1000));
        return HttpResponse.json({});
      }),
    );
    const abort = new AbortController();
    const upload = uploadClip(1, file, "blocks", () => undefined, abort.signal);
    abort.abort();
    await expect(upload).rejects.toMatchObject({ name: "AbortError" });
  });
});
