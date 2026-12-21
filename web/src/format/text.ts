/**
 * Text length as the server measures it: pydantic `max_length` uses Python's `len`, which counts code points, so an
 * emoji counts once (a UTF-16 `.length` would count it twice).
 */
export function charCount(value: string): number {
  return [...value].length;
}

/** `value` cut to at most `max` code points, never splitting a surrogate pair. */
export function clipToChars(value: string, max: number): string {
  const points = [...value];
  return points.length <= max ? value : points.slice(0, max).join("");
}

/** What a blank mission name shows as, in the rail and the top bar alike. */
export const UNTITLED_MISSION = "Untitled mission";

/** The name verbatim; only a blank one is replaced, so a title never reads as empty. */
export function nameOrUntitled(name: string): string {
  return name.trim() === "" ? UNTITLED_MISSION : name;
}

/** "1 line", "2 lines": the count and its noun, plural (with an s) for any count but one. */
export function countOf(count: number, noun: string): string {
  return `${count} ${noun}${count === 1 ? "" : "s"}`;
}
