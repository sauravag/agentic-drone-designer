/**
 * The sheet's marks against a run: which values differ from the run's own, and how that is said. Words and formatting
 * only: the run's values come from the server, and a unit is the one the server's label names.
 */
import type { FieldValue } from "../api/types";
import { formatFieldValue } from "../format/number";
import type { SheetField } from "./sheetModel";
import type { SectionWords } from "./SheetRow";

/** What a re-run's sheet is compared with. */
export interface RunMarks {
  /** The run's own value of every field. */
  values: Record<string, FieldValue>;
  /** Field key -> why it cannot be changed here. */
  locked: Record<string, string>;
}

export const AS_IN_RUN = "as in the run";
export const CHANGED = "changed";
const EMPTY = "empty";

export const changedText = (was: string): string => `${CHANGED}, was ${was}`;

/** The words of the assumptions and the kit in a re-run. */
export const RUN_WORDS: SectionWords = {
  same: AS_IN_RUN, changed: CHANGED, changedFrom: changedText, reset: "Back to the run's values",
};

/** "(m/s)", "(MPa), for boom stiffness": brackets around one word. "(skin to centreline)" is a remark, not a unit. */
const BRACKETED_WORD = /\(([^()\s,]+)\)/g;
/** Bracketed in a label but no unit: a possessive ("Young's"), and a share of one. */
const NO_UNIT = /'|^fraction$/;

/** The unit a number's label names, or null when it has none. */
export function unitOf(label: string): string | null {
  return [...label.matchAll(BRACKETED_WORD)].map((match) => match[1]!).find((word) => !NO_UNIT.test(word)) ?? null;
}

/** A number, or a list of them, with the unit its label names. */
export function withUnit(text: string, label: string): string {
  if (text === "") return EMPTY;
  const unit = unitOf(label);
  return unit === null ? text : `${text} ${unit}`;
}

/** The run's value as the sheet would show it, with its unit. */
export function runValueText(field: SheetField, value: FieldValue): string {
  if (value === null || value === "") return EMPTY;
  const text = formatFieldValue(field, value);
  return field.kind === "number" ? withUnit(text, field.label) : text;
}

/**
 * Whether the field would be sent as a change of the run's value, however small. As the server judges it
 * (`_is_edited` in src/ui/edit_change.py), so the marks and the review agree: a hand limit has a tolerance.
 */
export function isChangedFromRun(field: SheetField, value: FieldValue, run: FieldValue): boolean {
  if (typeof value === "number" && typeof run === "number") {
    const tolerance = field.kind === "number" ? field.tolerance : undefined;
    return tolerance === undefined ? value !== run : !(Math.abs(value - run) < tolerance);
  }
  return !Object.is(value, run);
}
