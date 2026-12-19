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

/** The field whose label starts the error; the longest label wins, as one label may start another. */
function fieldFor(detail: string, model: SheetModel): { key: string; label: string } | null {
  let best: { key: string; label: string } | null = null;
  for (const [key, field] of model.byKey) {
    const fits = detail.startsWith(`${field.label}${LABEL_SEPARATOR}`);
    if (fits && (best === null || field.label.length > best.label.length)) best = { key, label: field.label };
  }
  return best;
}

export function splitFieldErrors(details: readonly string[], model: SheetModel,
  sent: Record<string, FieldValue>): SplitFieldErrors {
  const onFields = new Map<string, ServerFieldError>();
  const rest: string[] = [];
  for (const detail of details) {
    const field = fieldFor(detail, model);
    if (field === null || onFields.has(field.key)) {
      rest.push(detail);
      continue;
    }
    const message = detail.slice(field.label.length + LABEL_SEPARATOR.length);
    onFields.set(field.key, { message, value: sent[field.key] ?? null });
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
