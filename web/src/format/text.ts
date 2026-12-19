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
