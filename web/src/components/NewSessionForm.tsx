import { type SyntheticEvent, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";

import { useCreateSession } from "../api/queries";
import { errorText } from "../errors";
import { today } from "../format";
import { card, input, label, primary } from "./ui";

export function NewSessionForm() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const create = useCreateSession();
  const [day, setDay] = useState(today);
  const [place, setPlace] = useState("");
  const [notes, setNotes] = useState("");

  const submit = (e: SyntheticEvent<HTMLFormElement>) => {
    e.preventDefault();
    create.mutate(
      { day, place: place.trim(), notes: notes.trim() },
      { onSuccess: (session) => void navigate(`/sessions/${session.id}`) },
    );
  };

  return (
    <form onSubmit={submit} aria-labelledby="new-session" className={card + " space-y-3"}>
      <h2 id="new-session" className="font-medium">
        {t("newSession.title")}
      </h2>
      <div className="grid gap-3 sm:grid-cols-[10rem_1fr]">
        <label className={label}>
          {t("newSession.day")}
          <input
            type="date"
            required
            value={day}
            onChange={(e) => {
              setDay(e.target.value);
            }}
            className={input + " mt-1"}
          />
        </label>
        <label className={label}>
          {t("newSession.place")}
          <input
            maxLength={200}
            value={place}
            placeholder={t("newSession.placeholder")}
            onChange={(e) => {
              setPlace(e.target.value);
            }}
            className={input + " mt-1"}
          />
        </label>
      </div>
      <label className={label}>
        {t("newSession.notes")}
        <textarea
          rows={2}
          maxLength={5000}
          value={notes}
          placeholder={t("newSession.notesPlaceholder")}
          onChange={(e) => {
            setNotes(e.target.value);
          }}
          className={input + " mt-1"}
        />
      </label>
      {create.isError && (
        <p role="alert" className="text-sm text-track-700 dark:text-track-500">
          {errorText(create.error, t)}
        </p>
      )}
      <button type="submit" disabled={create.isPending} className={primary}>
        {create.isPending ? t("newSession.creating") : t("newSession.create")}
      </button>
    </form>
  );
}
