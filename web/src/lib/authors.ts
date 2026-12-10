/** Author names as the library keeps them (family name, particle, given names, suffix): helpers for the detail pane. Pure, so web/tests can check them. */

export type AuthorLike = { family: string; particle: string; given: string; suffix: string; literal: string; guess: boolean };

/** The name written before the comma, particle included: "van den Bovenkamp". */
export function surname(a: AuthorLike): string {
  return a.literal || [a.particle, a.family].filter(Boolean).join(" ");
}

/** "van den Bovenkamp, M" or "Smith, John, Jr": the form the editing box shows and the server reads back without guessing. */
export function reversedName(a: AuthorLike): string {
  if (a.literal) return a.literal;
  return [surname(a), a.given, a.suffix].filter(Boolean).join(", ");
}

/** One author per line, in the form the server reads back exactly. */
export function authorLines(list: AuthorLike[]): string {
  return list.map(reversedName).join("\n");
}

/** The names that were split from text and may be wrong, as they read ("M van den Bovenkamp"). */
export function guessedNames(list: AuthorLike[]): string[] {
  return list.filter((a) => a.guess).map((a) => (a.literal || [a.given, a.particle, a.family, a.suffix].filter(Boolean).join(" ")));
}

/** The family name of the first author in lower case, for sorting; empty when there are no authors. */
export function firstFamily(list: AuthorLike[]): string {
  const a = list[0];
  return a ? (a.literal || a.family).toLowerCase() : "";
}
