/**
 * A 422 from `POST /api/runs` lists field errors as "<form label>: <message>" (`src/api/errors.py`). Those that name a
 * sheet field are also marked on that field (the thread lists them all). Matching is on the schema's own labels.
 */
import type { FieldValue } from "../api/types";
import type { SheetModel } from "../sheet/sheetModel";
import { fieldsRead } from "../sheet/sheetRules";

/** A server error on one field, with the values it was about: it shows only while they are all still on the sheet. */
export interface ServerFieldError {
  message: string;
  value: FieldValue;
  /** For a rule between fields: what else it read. */
  others?: Readonly<Record<string, FieldValue>>;
}

export type ServerFieldErrors = ReadonlyMap<string, ServerFieldError>;

export interface SplitFieldErrors {
  onFields: ServerFieldErrors;
  rest: string[];
}

const LABEL_SEPARATOR = ": ";

/** The field whose label starts the error, with the rest of it; the longest label wins, as one may start another. */
export function fieldFor<T extends { label: string }>(detail: string, fields: Iterable<T>):
  { field: T; message: string } | null {
  const [field] = [...fields].filter(({ label }) => detail.startsWith(`${label}${LABEL_SEPARATOR}`))
    .sort((a, b) => b.label.length - a.label.length);
  return field === undefined ? null
    : { field, message: detail.slice(field.label.length + LABEL_SEPARATOR.length) };
}

export function splitFieldErrors(details: readonly string[], model: SheetModel,
  sent: Record<string, FieldValue>): SplitFieldErrors {
  const onFields = new Map<string, ServerFieldError>();
  const rest: string[] = [];
  for (const detail of details) {
    const found = fieldFor(detail, model.byKey.values());
    if (found === null || onFields.has(found.field.key)) {
      rest.push(detail);
      continue;
    }
    const { field: { key }, message } = found;
    const others = fieldsRead(key, message).filter((name) => name !== key);
    onFields.set(key, { message, value: sent[key] ?? null,
      ...(others.length > 0 && { others: Object.fromEntries(others.map((name) => [name, sent[name] ?? null])) }) });
  }
  return { onFields, rest };
}

function stillHolds(key: string, { value, others = {} }: ServerFieldError,
  values: Record<string, FieldValue>): boolean {
  return Object.entries({ ...others, [key]: value }).every(([name, sent]) => Object.is(values[name] ?? null, sent));
}

/** What the sheet shows: the server's errors, while what they are about is unchanged, under its own (which win). */
export function withServerErrors(local: ReadonlyMap<string, string>, server: ServerFieldErrors,
  values: Record<string, FieldValue>): ReadonlyMap<string, string> {
  if (server.size === 0) return local;
  const current = [...server].filter(([key, error]) => stillHolds(key, error, values));
  return new Map([...current.map(([key, error]) => [key, error.message] as const), ...local]);
}
