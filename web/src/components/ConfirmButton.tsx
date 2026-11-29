import { useState } from "react";
import { useTranslation } from "react-i18next";

import { danger, subtle } from "./ui";

interface Props {
  label: string;
  confirm: string;
  ariaLabel?: string;
  disabled?: boolean;
  title?: string;
  onConfirm: () => void;
}

/** A destructive action asked twice, in the page (no blocking browser dialog). */
export function ConfirmButton({ label, confirm, ariaLabel, disabled, title, onConfirm }: Props) {
  const { t } = useTranslation();
  const [asking, setAsking] = useState(false);
  if (!asking) {
    return (
      <button
        type="button"
        className={subtle}
        aria-label={ariaLabel}
        disabled={disabled}
        title={title}
        onClick={() => {
          setAsking(true);
        }}
      >
        {label}
      </button>
    );
  }
  return (
    <span className="inline-flex gap-1">
      <button
        type="button"
        className={danger}
        onClick={() => {
          setAsking(false);
          onConfirm();
        }}
      >
        {confirm}
      </button>
      <button
        type="button"
        className={subtle}
        onClick={() => {
          setAsking(false);
        }}
      >
        {t("session.cancel")}
      </button>
    </span>
  );
}
