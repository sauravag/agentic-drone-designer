/** The laser kit settings' rules on the page, from the schema's form: bounds, errors and what counts as changed. */
import type {
  KitCell, KitColumn, KitFieldSpec, KitForm, KitFormSchema, KitListSpec, KitRow, KitTableSpec,
} from "../api/types";
import { parseNumberText } from "../format/number";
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
/** The id of a table's "Add row" button. */
export const kitAddRowId = (table: KitTableKey): string => `${kitInputId(table)}-add`;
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

// What the server's review calls the same (src/ui/kit_diff.py): 12 digits of a number, a list's entries whatever is
// between them, and a text without the spaces around it. Pinned by tests/test_web_small_edits.py.
const SIGNIFICANT_DIGITS = 12;
const LIST_SEPARATORS = /[,\s]+/;
/** The one text column that holds a list. */
const FAMILIES_COLUMN = "Families";

function isSameNumber(a: number, b: number): boolean {
  return a === b || a.toPrecision(SIGNIFICANT_DIGITS) === b.toPrecision(SIGNIFICANT_DIGITS);
}

/** The list's numbers, or null when an entry is not one. */
function listNumbers(text: string): number[] | null {
  const numbers = entriesOf(text).map(parseNumberText);
  return numbers.every((entry) => entry !== null) ? numbers : null;
}

export function isListChanged(a: string, b: string): boolean {
  if (a === b) return false;
  const [left, right] = [listNumbers(a), listNumbers(b)];
  if (left === null || right === null) return true;
  return left.length !== right.length || left.some((entry, index) => !isSameNumber(entry, right[index]!));
}

const isBlankCell = (cell: KitCell | undefined): boolean => cell === undefined || cell === null || cell === "";

/** A row with nothing in it: the server skips it, and does not count it when it names a row. */
export function isBlankRow(row: KitRow): boolean {
  return Object.values(row).every(isBlankCell);
}

const entriesOf = (text: string): string[] => text.split(LIST_SEPARATORS).filter((entry) => entry !== "");

function isSameText(column: string, a: string, b: string): boolean {
  return column === FAMILIES_COLUMN ? entriesOf(a).join() === entriesOf(b).join() : a.trim() === b.trim();
}

function isSameCell(column: string, a: KitCell | undefined, b: KitCell | undefined): boolean {
  if (typeof a === "number" && typeof b === "number") return isSameNumber(a, b);
  if (typeof a === "string" && typeof b === "string") return isSameText(column, a, b);
  return isBlankCell(a) && isBlankCell(b);
}

function isSameRow(a: KitRow, b: KitRow): boolean {
  const columns = [...new Set([...Object.keys(a), ...Object.keys(b)])];
  return columns.every((column) => isSameCell(column, a[column], b[column]));
}

export function isTableChanged(a: readonly KitRow[], b: readonly KitRow[]): boolean {
  if (a === b) return false;
  const left = a.filter((row) => !isBlankRow(row));
  const right = b.filter((row) => !isBlankRow(row));
  return left.length !== right.length || left.some((row, index) => !isSameRow(row, right[index]!));
}

export function isSettingChanged(a: KitForm, b: KitForm, key: string): boolean {
  const [left, right] = [a.values[key] ?? null, b.values[key] ?? null];
  return left === null || right === null ? left !== right : !isSameNumber(left, right);
}

/** Where a changed table is shown: the first cell of its first changed row, or "Add row" when rows only went. */
function changedTableId(key: KitTableKey, kit: KitForm, base: KitForm): string {
  const index = kit[key].findIndex((row, i) => base[key][i] === undefined || !isSameRow(row, base[key][i]!));
  return index === -1 ? kitAddRowId(key) : kitInputId(kitErrorKey(key, index, 0));
}

/** The id of the first control that differs from the base's, in the order shown, or null. */
export function firstChangedKitId(form: KitFormSchema, kit: KitForm, base: KitForm): string | null {
  const settings = (specs: readonly KitFieldSpec[]): string[] =>
    specs.filter(({ key }) => isSettingChanged(kit, base, key)).map(({ key }) => kitInputId(key));
  const ids = [
    ...settings(form.core),
    ...form.tables.filter(({ key }) => isTableChanged(kit[key], base[key]))
      .map(({ key }) => changedTableId(key, kit, base)),
    ...form.lists.filter(({ key }) => isListChanged(kit[key], base[key])).map(({ key }) => kitInputId(key)),
    ...settings(form.advanced),
  ];
  return ids[0] ?? null;
}

/** How many settings, tables and lists differ; a table or a list counts once. */
export function changedKitCount(a: KitForm, b: KitForm): number {
  const keys = [...new Set([...Object.keys(a.values), ...Object.keys(b.values)])];
  const stock = [isTableChanged(a.sheets, b.sheets), isTableChanged(a.tubes, b.tubes),
    isListChanged(a.rods, b.rods), isListChanged(a.dbox, b.dbox)];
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
