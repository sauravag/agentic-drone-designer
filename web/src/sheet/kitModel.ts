/** The laser kit settings' rules on the page, from the schema's form: bounds, errors and what counts as changed. */
import type {
  KitCell, KitColumn, KitFieldSpec, KitForm, KitFormSchema, KitListSpec, KitRow, KitTableSpec,
} from "../api/types";
import { assumptionError, type AssumptionField } from "./assumptionModel";
import { ENTER_A_NUMBER } from "./validate";

export const ENTER_A_WHOLE_NUMBER = "Enter a whole number.";

export type KitTableKey = KitTableSpec["key"];
export type KitListKey = KitListSpec["key"];

/** What one entry of a table or list is called, as the server's errors call it (tests/test_web_kit_errors.py). */
export const KIT_NOUNS: Readonly<Record<KitTableKey | KitListKey, string>> = {
  sheets: "Sheet", tubes: "Tube", rods: "Rod", dbox: "D-box sheet",
};

// The section's errors are one map. Its keys: a setting's, a table's or list's, a row's, a cell's, or the whole kit's.
/** The key of an error that names no part of the kit. */
export const KIT_SECTION_ERROR = "laser_kit";
/** The key of a row's error ("tubes.3"), or of one cell's ("tubes.3.1"), by their places in the table. */
export const kitErrorKey = (table: KitTableKey, row: number, column?: number): string =>
  [table, row, ...(column === undefined ? [] : [column])].join(".");

/** The element id of a setting, list or cell, from its error key: its own prefix, as the assumptions have. */
export const kitInputId = (key: string): string => `kit-${key}`;
export const kitErrorId = (key: string): string => `${kitInputId(key)}-error`;

/** A setting as an assumption, so one set of bound checks and words serves both. */
export function kitField(spec: KitFieldSpec): AssumptionField {
  return { key: spec.key, label: spec.label, min: spec.min, max: spec.max, minExclusive: spec.min_exclusive,
    maxExclusive: false };
}

function settingError(spec: KitFieldSpec, value: number | null): string | null {
  const error = assumptionError(kitField(spec), value);
  if (error !== null) return error;
  return spec.whole && !Number.isInteger(value) ? ENTER_A_WHOLE_NUMBER : null;
}

type KeyedError = readonly [string, string];

function settingErrors(specs: readonly KitFieldSpec[], kit: KitForm): KeyedError[] {
  return specs.flatMap((spec) => {
    const error = settingError(spec, kit.values[spec.key] ?? null);
    return error === null ? [] : [[spec.key, error] as const];
  });
}

/** Text in a number column is what the person typed that is no number: kept to be fixed, and never sent. */
const isUnreadable = (column: KitColumn, cell: KitCell | undefined): boolean =>
  column.kind === "number" && typeof cell === "string" && cell !== "";

function unreadableCells({ key, columns }: KitTableSpec, kit: KitForm): KeyedError[] {
  return kit[key].flatMap((row, index) => columns.flatMap((column, at) =>
    (isUnreadable(column, row[column.name]) ? [[kitErrorKey(key, index, at), ENTER_A_NUMBER] as const] : [])));
}

/**
 * What blocks Design, by error key and in the order shown: the number settings, and the cells whose text is no number.
 * The server checks the rest of the stock tables and the lists, in its own words.
 */
export function kitErrors(form: KitFormSchema, kit: KitForm): ReadonlyMap<string, string> {
  return new Map([...settingErrors(form.core, kit), ...form.tables.flatMap((table) => unreadableCells(table, kit)),
    ...settingErrors(form.advanced, kit)]);
}

const isBlankCell = (cell: KitCell | undefined): boolean => cell === undefined || cell === null || cell === "";

/** A row with nothing in it: the server skips it, and does not count it when it names a row. */
export function isBlankRow(row: KitRow): boolean {
  return Object.values(row).every(isBlankCell);
}

function isSameRow(a: KitRow, b: KitRow): boolean {
  return [...new Set([...Object.keys(a), ...Object.keys(b)])]
    .every((column) => Object.is(a[column], b[column]) || (isBlankCell(a[column]) && isBlankCell(b[column])));
}

export function isTableChanged(a: readonly KitRow[], b: readonly KitRow[]): boolean {
  if (a === b) return false;
  const left = a.filter((row) => !isBlankRow(row));
  const right = b.filter((row) => !isBlankRow(row));
  return left.length !== right.length || left.some((row, index) => !isSameRow(row, right[index]!));
}

export function isSettingChanged(a: KitForm, b: KitForm, key: string): boolean {
  return !Object.is(a.values[key] ?? null, b.values[key] ?? null);
}

/** How many settings, tables and lists differ; a table or a list counts once. */
export function changedKitCount(a: KitForm, b: KitForm): number {
  const keys = [...new Set([...Object.keys(a.values), ...Object.keys(b.values)])];
  const stock = [isTableChanged(a.sheets, b.sheets), isTableChanged(a.tubes, b.tubes), a.rods !== b.rods,
    a.dbox !== b.dbox];
  return keys.filter((key) => isSettingChanged(a, b, key)).length + stock.filter(Boolean).length;
}

export function isKitChanged(a: KitForm, b: KitForm): boolean {
  return a !== b && changedKitCount(a, b) > 0;
}

/** The help, or null when it only repeats the label, as most of the allowables' does. */
export function helpBeyondLabel(label: string, help: string): string | null {
  const text = help.trim();
  return text === "" || text.replace(/\.$/, "") === label ? null : text;
}
