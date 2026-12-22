/**
 * The leaf pieces the response guards share: the Malformed signal, the strict readers and the DataTable reader.
 * Imports nothing from the other guards, so runDetailGuards and chatGuards never import each other.
 */
import type { DataTable } from "./types";

type Json = Record<string, unknown>;

export class Malformed extends Error {}

export function isObject(raw: unknown): raw is Json {
  return typeof raw === "object" && raw !== null && !Array.isArray(raw);
}

export function bad(): never {
  throw new Malformed();
}

export function obj(raw: unknown): Json {
  return typeof raw === "object" && raw !== null && !Array.isArray(raw) ? (raw as Json) : bad();
}

export function str(raw: unknown): string {
  return typeof raw === "string" ? raw : bad();
}

/** A string, or null for a missing, null or wrong-typed value. */
export function textOrNull(raw: unknown): string | null {
  return typeof raw === "string" ? raw : null;
}

/** A row fitted to the header: a short row is padded with empty cells and a long one trimmed (payload-placement's
 * longer rows, or an older server's shorter ones, still show rather than losing the whole table). */
function fitRow(cells: string[], width: number): string[] {
  return Array.from({ length: width }, (_, i) => cells[i] ?? "");
}

export function dataTable(raw: unknown): DataTable {
  const o = obj(raw);
  const columns = Array.isArray(o.columns) ? o.columns.map(str) : bad();
  const rows = Array.isArray(o.rows) ? o.rows.map((row) => fitRow(Array.isArray(row) ? row.map(str) : bad(),
    columns.length)) : bad();
  return { columns, rows };
}

export function tableOrNull(raw: unknown): DataTable | null {
  try {
    return dataTable(raw);
  } catch {
    return null;
  }
}

