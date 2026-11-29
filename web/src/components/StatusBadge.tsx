import { useTranslation } from "react-i18next";

import type { ClipStatus } from "../api/client";

const STYLE: Record<ClipStatus, string> = {
  uploading: "bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-300",
  queued: "bg-stone-100 text-stone-700 dark:bg-stone-800 dark:text-stone-300",
  running: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300",
  done: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300",
  failed: "bg-track-100 text-track-700 dark:bg-track-700/30 dark:text-track-100",
};

export function StatusBadge({ status, count }: { status: ClipStatus; count?: number }) {
  const { t } = useTranslation();
  return (
    <span
      className={"inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs " + STYLE[status]}
    >
      {count !== undefined && <span className="font-mono tabular-nums">{count}</span>}
      {t(`status.${status}`)}
    </span>
  );
}
