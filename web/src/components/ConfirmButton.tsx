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
  // Becoming busy while asking (an analysis started) cancels the question.
  if (!asking || disabled) {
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
