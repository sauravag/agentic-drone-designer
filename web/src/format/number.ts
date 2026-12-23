/**
 * Display formatting only. Every number comes from the API; the browser never derives an engineering value
 * (spec Goal 5). It applies the schema's printf `%.Nf`, option labels and "yes"/"no", nothing more.
 */
import type { FieldValue } from "../api/types";
import type { SheetField } from "../sheet/sheetModel";

const FIXED_FORMAT = /^%\.(\d+)f$/;
/** `Number.prototype.toFixed` accepts 0–100 digits. */
const MAX_FIXED_DIGITS = 100;
/** Plain decimals only: optional sign, digits with an optional fraction (".5" and "7." too). No hex, binary, octal or exponent. */
const DECIMAL_TEXT = /^[+-]?(?:\d+\.?\d*|\.\d+)$/;
/** "-0", "-0.00": a negative value that rounded to zero. */
const NEGATIVE_ZERO_TEXT = /^-0(?:\.0*)?$/;
export const EMPTY_VALUE_TEXT = "—";

/** For readings. `%.Nf` becomes `toFixed(N)`; any other format, or none, shows the number as JavaScript prints it. */
export function formatNumber(value: number, format: string | null): string {
  const match = format === null ? null : FIXED_FORMAT.exec(format);
  const digits = match ? Number(match[1]) : Number.NaN;
  const text = !Number.isInteger(digits) || digits > MAX_FIXED_DIGITS ? String(value) : value.toFixed(digits);
  // Never show "-0.00": drop the sign once rounding has left nothing but zeros.
  return NEGATIVE_ZERO_TEXT.test(text) ? text.slice(1) : text;
}

/** The most decimals every browser's `toLocaleString` accepts. */
const MAX_DECIMALS = 20;

/** Every digit of `value`, in the plain decimals the boxes take (never "1e-7"). */
function exactText(value: number): string {
  const text = String(value);
  if (!text.includes("e")) return text;
  return value.toLocaleString("en-US", { useGrouping: false, maximumFractionDigits: MAX_DECIMALS });
}

/** How a field shows its numbers. */
export interface NumberLook {
  format: string | null;
  /** The field's long default, which `format` rounds (see `NumberSheetField`). */
  roundedDefault?: number;
}

/** The significant digits of a number nobody typed, as in the server's own text ("27.7778"). */
const SHOWN_DIGITS = 6;
/** Enough to tell any two different numbers apart. */
const ALL_DIGITS = 17;

/** `value` to `digits` significant digits, but never rounded in its whole part. */
function toDigits(value: number, digits: number): number {
  const wholeDigits = Math.trunc(Math.abs(value)).toFixed(0).length;
  return digits >= ALL_DIGITS ? value : Number(value.toPrecision(Math.max(digits, wholeDigits)));
}

/** In the field's format where that says all of the digits asked for ("2.0"), else with those digits ("2.04"). */
function inputText(value: number, { format, roundedDefault }: NumberLook, digits: number): string {
  if (value === roundedDefault) return formatNumber(value, format);
  const shown = toDigits(value, digits);
  const text = formatNumber(shown, format);
  return Number(text) === shown && !text.includes("e") ? text : exactText(shown);
}

/**
 * A number of the sheet as its box shows it. One the person typed (`isTyped`) shows every digit; a long one from a
 * description, a run or a proposal shows six. The box still holds, and sends, the exact value.
 */
export function formatInputNumber(value: number, look: NumberLook, isTyped: boolean): string {
  return inputText(value, look, isTyped ? ALL_DIGITS : SHOWN_DIGITS);
}

/** A changed number and what it was, with enough digits that the two never look the same. */
export function formatNumberChange(look: NumberLook, value: number, isTyped: boolean,
  was: number): { text: string; was: string } {
  const pairs = Array.from({ length: ALL_DIGITS - SHOWN_DIGITS + 1 }, (_, i) => SHOWN_DIGITS + i).map((digits) => ({
    text: inputText(value, look, isTyped ? ALL_DIGITS : digits), was: inputText(was, look, digits) }));
  return pairs.find((pair) => pair.text !== pair.was) ?? pairs[0]!;
}

/** A bound as people write it: the shortest form ("0.01", "200"). */
export function boundText(value: number): string {
  return String(value);
}

/**
 * What the person typed, as a number; `null` for empty, half-typed ("-") or junk ("12abc", "Infinity") text.
 * Decimal notation only: `Number()` alone would read "0x10" as 16 and "1e3" as 1000.
 */
export function parseNumberText(text: string): number | null {
  const trimmed = text.trim();
  if (!DECIMAL_TEXT.test(trimmed)) return null;
  const value = Number(trimmed);
  return Number.isFinite(value) ? value + 0 : null; // + 0 makes "-0" a plain 0, which is what is sent
}

function yesNo(value: boolean): string {
  return value ? "yes" : "no";
}

/** Text as is; any other value (a list or object included) as its JSON, never "[object Object]". */
function asText(value: FieldValue): string {
  return typeof value === "string" ? value : JSON.stringify(value);
}

/** The look of a number in no field, or in a field that is not a number's. */
const PLAIN_LOOK: NumberLook = { format: null };

export const lookOf = (field: SheetField | undefined): NumberLook => (field?.kind === "number" ? field : PLAIN_LOOK);

/**
 * A sheet value as read-only text: option label, yes/no, the number as its box shows it, a dash for empty, or the text
 * itself.
 */
export function formatFieldValue(field: SheetField | undefined, value: FieldValue, isTyped = false): string {
  if (value === null) return EMPTY_VALUE_TEXT;
  if (field?.kind === "choice") {
    // An unknown value stays visible as itself, never swapped for an option.
    return field.options.find((option) => option.value === value)?.label ?? asText(value);
  }
  if (typeof value === "boolean") return yesNo(value);
  if (typeof value === "number") return formatInputNumber(value, lookOf(field), isTyped);
  // A list or object default is never on the sheet, so no note names it; should one, it shows as its JSON text.
  return asText(value);
}
