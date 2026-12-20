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

/** `%.Nf` becomes `toFixed(N)`; any other format, or none, shows the number as JavaScript prints it. */
export function formatNumber(value: number, format: string | null): string {
  const match = format === null ? null : FIXED_FORMAT.exec(format);
  const digits = match ? Number(match[1]) : Number.NaN;
  const text = !Number.isInteger(digits) || digits > MAX_FIXED_DIGITS ? String(value) : value.toFixed(digits);
  // Never show "-0.00": drop the sign once rounding has left nothing but zeros.
  return NEGATIVE_ZERO_TEXT.test(text) ? text.slice(1) : text;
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
  return Number.isFinite(value) ? value : null;
}

function yesNo(value: boolean): string {
  return value ? "yes" : "no";
}

/** Text as is; any other value (a list or object included) as its JSON, never "[object Object]". */
function asText(value: FieldValue): string {
  return typeof value === "string" ? value : JSON.stringify(value);
}

/** A sheet value as read-only text: option label, yes/no, formatted number, a dash for empty, or the text itself. */
export function formatFieldValue(field: SheetField | undefined, value: FieldValue): string {
  if (value === null) return EMPTY_VALUE_TEXT;
  if (field?.kind === "choice") {
    // An unknown value stays visible as itself, never swapped for an option.
    return field.options.find((option) => option.value === value)?.label ?? asText(value);
  }
  if (typeof value === "boolean") return yesNo(value);
  if (typeof value === "number") return formatNumber(value, field?.kind === "number" ? field.format : null);
  // A list or object default is never on the sheet, so no note names it; should one, it shows as its JSON text.
  return asText(value);
}
