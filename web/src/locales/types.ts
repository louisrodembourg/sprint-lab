import type { fr } from "./fr";

type Strings<T> = { [K in keyof T]: T[K] extends string ? string : Strings<T[K]> };

/** French is the reference: every other language must have exactly the same keys. */
export type Messages = Strings<typeof fr>;
