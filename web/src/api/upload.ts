import { ApiError, type ClipRead } from "./client";

export type StartType = ClipRead["start_type"];
export const VIDEO_EXTENSIONS = [".mp4", ".mov", ".m4v"] as const; // as the API (config.py)

export function isVideo(name: string): boolean {
  const lower = name.toLowerCase();
  return VIDEO_EXTENSIONS.some((ext) => lower.endsWith(ext));
}

function detail(body: string): string | undefined {
  try {
    const parsed: unknown = JSON.parse(body);
    if (typeof parsed === "object" && parsed !== null && "detail" in parsed) {
      const { detail } = parsed;
      if (typeof detail === "string") return detail;
    }
  } catch {
    // not JSON (proxy error page…)
  }
  return undefined;
}

/**
 * Upload one video with XMLHttpRequest: fetch() cannot report upload progress, and phone videos
 * weigh hundreds of MB. Resolves with the queued clip.
 */
export function uploadClip(
  sessionId: number,
  file: File,
  startType: StartType,
  onProgress: (fraction: number) => void,
  signal?: AbortSignal,
): Promise<ClipRead> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    const form = new FormData();
    form.append("file", file);
    form.append("start_type", startType);
    xhr.open("POST", `/api/sessions/${sessionId}/clips`);
    xhr.responseType = "text";
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable && e.total > 0) onProgress(e.loaded / e.total);
    };
    xhr.onload = () => {
      if (xhr.status < 200 || xhr.status >= 300) {
        reject(new ApiError(xhr.status, detail(xhr.responseText)));
        return;
      }
      try {
        resolve(JSON.parse(xhr.responseText) as ClipRead);
      } catch {
        reject(new ApiError(xhr.status, "the server answered without the clip"));
      }
    };
    xhr.onerror = () => {
      reject(new ApiError(0));
    };
    xhr.onabort = () => {
      reject(new DOMException("upload cancelled", "AbortError"));
    };
    signal?.addEventListener("abort", () => {
      xhr.abort();
    });
    xhr.send(form);
  });
}
