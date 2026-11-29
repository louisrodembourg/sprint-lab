import { useTranslation } from "react-i18next";

import { useHealth } from "../api/queries";

/** A dot telling whether the local analysis server answers. */
export function ApiStatus() {
  const { t } = useTranslation();
  const health = useHealth();
  if (health.isPending) return null;
  const online = health.isSuccess;
  const label = online ? t("api.online") : t("api.offline");
  return (
    <span role="status" title={label} className="inline-flex items-center gap-1.5 text-xs">
      <span
        aria-hidden
        className={"size-2 rounded-full " + (online ? "bg-emerald-500" : "bg-track-500")}
      />
      <span className="sr-only">{label}</span>
    </span>
  );
}
