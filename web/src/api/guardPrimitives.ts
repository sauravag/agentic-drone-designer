/**
 * The leaf pieces the response guards share: the Malformed signal, the strict readers, the tolerant list readers and
 * the DataTable reader. Imports nothing from the other guards, so runDetailGuards and chatGuards never import each other.
 */
import { ApiRequestError, BAD_RESPONSE_MESSAGE } from "./client";
import type { DataTable } from "./types";

type Json = Record<string, unknown>;
type Read<T> = (raw: unknown) => T;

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

export function num(raw: unknown): number {
  return typeof raw === "number" && Number.isFinite(raw) ? raw : bad();
}

export function bool(raw: unknown): boolean {
  return typeof raw === "boolean" ? raw : bad();
}

export function oneOf<T extends string>(allowed: readonly T[]): Read<T> {
  return (raw) => (allowed.includes(raw as T) ? (raw as T) : bad());
}

/** Null, or what `read` accepts; a missing key is not null. */
export function nullable<T>(read: Read<T>): Read<T | null> {
  return (raw) => (raw === null ? null : read(raw));
}

export function listOf<T>(read: Read<T>): Read<T[]> {
  return (raw) => (Array.isArray(raw) ? raw.map((item) => read(item)) : bad());
}

export function recordOf<T>(read: Read<T>): Read<Record<string, T>> {
  return (raw) => Object.fromEntries(Object.entries(obj(raw)).map(([key, value]) => [key, read(value)]));
}

/** What `read` returns, with a Malformed part turned into the bad-response error the app shows. */
export function orBadResponse<T>(read: () => T): T {
  try {
    return read();
  } catch (error) {
    if (!(error instanceof Malformed)) throw error;
    throw new ApiRequestError(0, "bad_response", BAD_RESPONSE_MESSAGE);
  }
}

/** The string items of a list; a missing or wrong-typed list reads as empty, a non-string item is dropped. */
export function stringsOf(raw: unknown): string[] {
  return Array.isArray(raw) ? raw.filter((item): item is string => typeof item === "string") : [];
}

/** Each readable item of a list; one that throws is dropped. */
export function keepGood<T>(raw: unknown, read: Read<T>): T[] {
  if (!Array.isArray(raw)) return [];
  return raw.flatMap((item) => {
    try {
      return [read(item)];
    } catch {
      return [];
    }
  });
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

