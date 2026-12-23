/**
 * A 422 from `POST /api/runs` lists field errors as "<form label>: <message>" (`src/api/errors.py`). Those that name a
 * sheet field are also marked on that field (the thread lists them all). Matching is on the schema's own labels.
 */
import type { FieldValue } from "../api/types";
import type { SheetModel } from "../sheet/sheetModel";

/** A server error on one field, with the value it was about: it shows only while the field still holds that value. */
export interface ServerFieldError {
  message: string;
  value: FieldValue;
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
    onFields.set(key, { message, value: sent[key] ?? null });
  }
  return { onFields, rest };
}

/** The errors the sheet shows: the server's, while their field is unchanged, under the sheet's own (which win). */
export function withServerErrors(local: ReadonlyMap<string, string>, server: ServerFieldErrors,
  values: Record<string, FieldValue>): ReadonlyMap<string, string> {
  if (server.size === 0) return local;
  const current = [...server].filter(([key, error]) => Object.is(values[key] ?? null, error.value));
  return new Map([...current.map(([key, error]) => [key, error.message] as const), ...local]);
}
