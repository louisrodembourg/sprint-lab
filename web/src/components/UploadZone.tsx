import { useQueryClient } from "@tanstack/react-query";
import { type DragEvent, useEffect, useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { keys, storeClip } from "../api/queries";
import { isVideo, type StartType, uploadClip, VIDEO_EXTENSIONS } from "../api/upload";
import { errorText } from "../errors";
import { readSetting, writeSetting } from "../storage";
import { Segmented } from "./Segmented";
import { card, subtle } from "./ui";

const START_KEY = "sprintlab.startType";
/** Uploads at a time: leaves browser connections free for the API (the worker is serial anyway). */
export const PARALLEL_UPLOADS = 2;

interface Upload {
  key: number;
  name: string;
  /** null while waiting for a free upload slot */
  progress: number | null;
  error?: string;
}

interface Props {
  sessionId: number;
  /** Told when uploads start and when the last one ends (the session must not be deleted). */
  onSendingChange?: (sending: boolean) => void;
}

/** The start type used last, three-point otherwise (the athlete's current training). */
function savedStartType(): StartType {
  return readSetting(START_KEY) === "blocks" ? "blocks" : "three_point";
}

export function UploadZone({ sessionId, onSendingChange }: Props) {
  const { t } = useTranslation();
  const client = useQueryClient();
  const inputId = useId();
  const nextKey = useRef(0);
  const aborts = useRef(new Set<AbortController>());
  const [startType, setStartType] = useState<StartType>(savedStartType);
  const [uploads, setUploads] = useState<Upload[]>([]);
  const [over, setOver] = useState(false);
  const waiting = useRef<{ key: number; file: File; startType: StartType }[]>([]);
  const running = useRef(0);
  const sending = uploads.some((u) => u.error === undefined);

  useEffect(() => {
    onSendingChange?.(sending);
  }, [sending, onSendingChange]);

  // Leaving the page cancels the uploads in flight (the server removes half uploads).
  useEffect(() => {
    const pending = aborts.current;
    const queue = waiting.current;
    return () => {
      queue.length = 0;
      for (const c of pending) c.abort();
    };
  }, []);

  const patch = (key: number, change: Partial<Upload>) => {
    setUploads((list) => list.map((u) => (u.key === key ? { ...u, ...change } : u)));
  };

  const pump = () => {
    while (running.current < PARALLEL_UPLOADS) {
      const next = waiting.current.shift();
      if (next === undefined) return;
      start(next.key, next.file, next.startType);
    }
  };

  const start = (key: number, file: File, type: StartType) => {
    running.current++;
    patch(key, { progress: 0 });
    const abort = new AbortController();
    aborts.current.add(abort);
    uploadClip(
      sessionId,
      file,
      type,
      (p) => {
        patch(key, { progress: p });
      },
      abort.signal,
    )
      .then((clip) => {
        storeClip(client, clip);
        void client.invalidateQueries({ queryKey: keys.sessions, exact: true });
        setUploads((list) => list.filter((u) => u.key !== key));
      })
      .catch((error: unknown) => {
        if (abort.signal.aborted) return;
        patch(key, { error: t("upload.failed", { name: file.name, message: errorText(error, t) }) });
      })
      .finally(() => {
        aborts.current.delete(abort);
        running.current--;
        if (!abort.signal.aborted) pump();
      });
  };

  const send = (file: File) => {
    const key = nextKey.current++;
    if (!isVideo(file.name)) {
      setUploads((list) => [
        ...list,
        { key, name: file.name, progress: null, error: t("upload.badType", { name: file.name }) },
      ]);
      return;
    }
    setUploads((list) => [...list, { key, name: file.name, progress: null }]);
    waiting.current.push({ key, file, startType });
  };

  const sendAll = (files: FileList | null) => {
    for (const file of files ?? []) send(file);
    pump();
  };

  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setOver(false);
    sendAll(e.dataTransfer.files);
  };

  const startTypes = (["three_point", "blocks"] as const).map((value) => ({
    value,
    label: t(`upload.startTypes.${value}`),
  }));

  return (
    <section aria-labelledby={`${inputId}-title`} className={card + " space-y-3"}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id={`${inputId}-title`} className="font-medium">
          {t("upload.title")}
        </h2>
        <Segmented
          label={t("upload.startType")}
          value={startType}
          options={startTypes}
          onChange={(value) => {
            writeSetting(START_KEY, value);
            setStartType(value);
          }}
        />
      </div>
      <div
        data-testid="dropzone"
        onDragOver={(e) => {
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => {
          setOver(false);
        }}
        onDrop={onDrop}
        className={
          "rounded-lg border-2 border-dashed p-6 text-center text-sm transition-colors " +
          (over
            ? "border-track-500 bg-track-50 dark:bg-track-700/10"
            : "border-stone-300 dark:border-stone-700")
        }
      >
        <p className="font-medium">{t("upload.drop")}</p>
        <p className="mt-1 text-stone-500 dark:text-stone-400">
          {t("upload.or")}{" "}
          <label
            htmlFor={inputId}
            className="cursor-pointer text-track-700 underline dark:text-track-500"
          >
            {t("upload.browse")}
          </label>
        </p>
        <input
          id={inputId}
          type="file"
          multiple
          accept={["video/mp4", "video/quicktime", ...VIDEO_EXTENSIONS].join(",")}
          className="sr-only"
          onChange={(e) => {
            sendAll(e.target.files);
            e.target.value = ""; // the same file can be chosen again
          }}
        />
        <p className="mt-2 text-xs text-stone-500 dark:text-stone-400">{t("upload.formats")}</p>
      </div>
      {uploads.length > 0 && (
        <ul className="space-y-2 text-sm">
          {uploads.map((u) => (
            <li key={u.key}>
              {u.error === undefined ? (
                <div>
                  <div className="flex justify-between gap-2">
                    <span className="truncate">{u.name}</span>
                    <span className="font-mono text-xs tabular-nums">
                      {u.progress === null
                        ? t("upload.waiting")
                        : t("upload.sending", { percent: Math.round(u.progress * 100) })}
                    </span>
                  </div>
                  <progress
                    value={u.progress ?? undefined}
                    max={1}
                    aria-label={u.name}
                    className="mt-1 h-1.5 w-full overflow-hidden rounded-full accent-track-600"
                  />
                </div>
              ) : (
                <div
                  role="alert"
                  className="flex items-start justify-between gap-2 text-track-700 dark:text-track-500"
                >
                  <span>{u.error}</span>
                  <button
                    type="button"
                    className={subtle}
                    onClick={() => {
                      setUploads((list) => list.filter((x) => x.key !== u.key));
                    }}
                  >
                    {t("upload.dismiss")}
                  </button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
