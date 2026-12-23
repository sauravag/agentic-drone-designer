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
  return text.includes("e") ? value.toLocaleString("en-US", { useGrouping: false, maximumFractionDigits: MAX_DECIMALS }) : text;
}

/**
 * A number the person can edit, or could have: in the schema's format where that says all of it ("2.0"), else with
 * every digit ("2.04"), so that what is shown is what is sent. The one exception is `roundedValue`, a field's own
 * default that nobody typed (see `SheetField`).
 */
export function formatInputNumber(value: number, format: string | null, roundedValue: number | null = null): string {
  const text = formatNumber(value, format);
  if (value === roundedValue) return text;
  return Number(text) === value && !text.includes("e") ? text : exactText(value);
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

/** A sheet value as read-only text: option label, yes/no, the number as its box shows it, a dash for empty, or the text itself. */
export function formatFieldValue(field: SheetField | undefined, value: FieldValue): string {
  if (value === null) return EMPTY_VALUE_TEXT;
  if (field?.kind === "choice") {
    // An unknown value stays visible as itself, never swapped for an option.
    return field.options.find((option) => option.value === value)?.label ?? asText(value);
  }
  if (typeof value === "boolean") return yesNo(value);
  if (typeof value === "number") {
    return field?.kind === "number" ? formatInputNumber(value, field.format, field.roundedDefault)
      : formatInputNumber(value, null);
  }
  // A list or object default is never on the sheet, so no note names it; should one, it shows as its JSON text.
  return asText(value);
}
