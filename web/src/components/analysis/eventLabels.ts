import type { TFunction } from "i18next";

import type { Schemas } from "../../api/client";

type Event = Schemas["Event"];

/** "1er mouvement", "Pose 2"… in the UI language. */
export function eventLabel(event: Event, t: TFunction): string {
  return t(`events.${event.name}`, { step: event.step ?? "" });
}
