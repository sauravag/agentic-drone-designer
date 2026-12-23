/**
 * The sheet's marks against a run: which values differ from the run's own, and how that is said. Words and formatting
 * only: the run's values come from the server, and a unit is the one the server's label names.
 */
import type { FieldValue } from "../api/types";
import { formatFieldValue, formatNumberChange } from "../format/number";
import { isWithinTolerance, type NumberSheetField, type SheetField } from "./sheetModel";
import type { SectionWords } from "./SheetRow";

/** What a re-run's sheet is compared with. */
export interface RunMarks {
  /** The run's own value of every field. */
  values: Record<string, FieldValue>;
  /** Where the sheet started: the run's values with the proposal in them. Any other value was typed. */
  start: Record<string, FieldValue>;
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

/**
 * The same for a part the run does not record: the sheet starts it at the defaults, which are not the run's values. The
 * review's "This run" column says it in the same words (`NOT_RECORDED` in src/api/rerun_service.py).
 */
export const UNRECORDED_WORDS: SectionWords = {
  same: "default, not recorded", sameCounted: "at default, not recorded", changed: CHANGED,
  changedFrom: (was) => `${CHANGED}, default was ${was}`, reset: "Back to the defaults",
};

/** The words for a part of a run's sheet; `note` is the draft's, which is there when the run does not record it. */
export const wordsFor = (note: string | null): SectionWords => (note === null ? RUN_WORDS : UNRECORDED_WORDS);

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
    return value !== run && !isWithinTolerance(field, value, run);
  }
  return !Object.is(value, run);
}

/** What a number's box and its mark say: `was` with its unit, and with digits enough to tell it from the box's. */
export function numberTexts(field: NumberSheetField, value: FieldValue, run: FieldValue,
  isTyped: boolean): { text: string; was: string } {
  if (typeof value === "number" && typeof run === "number" && isChangedFromRun(field, value, run)) {
    const { text, was } = formatNumberChange(field, value, isTyped, run);
    return { text, was: withUnit(was, field.label) };
  }
  const text = typeof value === "number" ? formatFieldValue(field, value, isTyped) : "";
  return { text, was: runValueText(field, run) };
}
