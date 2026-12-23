import type { ChangeJson, RerunSource } from "../api/types";

/**
 * One change as text, so that it is known again when a new answer brings the same change in a new object. The page only
 * compares it; the server writes every change with its fields in the same order.
 */
export function changeKey(source: RerunSource, change: ChangeJson | null): string {
  return `${source}:${JSON.stringify(change)}`;
}

/** React keys for a list by what each item is, not by its place; an item that repeats is numbered. */
export function uniqueKeys(keys: readonly string[]): string[] {
  return keys.map((key, i) => `${key}#${keys.slice(0, i).filter((before) => before === key).length}`);
}
