/** Sheet validation: what is wrong with one field's value, in words the person can act on. */
import type { FieldValue } from "../api/types";
import { boundText } from "../format/number";
import type { SheetField, SheetModel } from "./sheetModel";

export const ENTER_A_NUMBER = "Enter a number.";
export const PICK_AN_OPTION = "Pick one of the options.";
export const PICK_YES_OR_NO = "Pick yes or no.";
export const NOT_EMPTY = "This can't be empty.";

/** The bound messages, shared with the design assumptions so one rule has one wording. */
export const betweenMessage = (min: number, max: number): string =>
  `Enter a value from ${boundText(min)} to ${boundText(max)}.`;
export const atLeastMessage = (min: number): string => `Enter a value of ${boundText(min)} or more.`;
export const atMostMessage = (max: number): string => `Enter a value of ${boundText(max)} or less.`;
export const aboveMessage = (min: number): string => `Enter a value above ${boundText(min)}.`;
export const belowMessage = (max: number): string => `Enter a value below ${boundText(max)}.`;

// One-sided bounds never come from the schema's number sections, but the type allows them.
function rangeError(value: number, min: number | null, max: number | null): string | null {
  if (min !== null && value < min) return max !== null ? betweenMessage(min, max) : atLeastMessage(min);
  if (max !== null && value > max) return min !== null ? betweenMessage(min, max) : atMostMessage(max);
  return null;
}

function textError(value: FieldValue, maxLength: number | null): string | null {
  if (typeof value !== "string" || value.trim() === "") return NOT_EMPTY;
  // Count code points, as the server does (pydantic `max_length` uses Python's len), so an emoji counts once.
  if (maxLength !== null && [...value].length > maxLength) return `Keep it to ${maxLength} characters or fewer.`;
  return null;
}

/** `null` when the value is fine for the field, else the message to show beside it. */
export function fieldError(field: SheetField, value: FieldValue): string | null {
  switch (field.kind) {
    case "number":
      if (typeof value !== "number" || !Number.isFinite(value)) return ENTER_A_NUMBER;
      return rangeError(value, field.min, field.max);
    case "choice":
      // Strict equality: the string "2" is not the option 2.
      return field.options.some((option) => option.value === value) ? null : PICK_AN_OPTION;
    case "boolean":
      return typeof value === "boolean" ? null : PICK_YES_OR_NO;
    case "text":
      return textError(value, field.maxLength);
  }
}

/** Every rendered field's error, keyed by field; a value missing from `values` counts as empty. */
export function sheetErrors(model: SheetModel, values: Record<string, FieldValue>): ReadonlyMap<string, string> {
  const errors = new Map<string, string>();
  for (const [key, field] of model.byKey) {
    const message = fieldError(field, values[key] ?? null);
    if (message !== null) errors.set(key, message);
  }
  return errors;
}
