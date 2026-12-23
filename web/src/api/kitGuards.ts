/**
 * Guards for the laser kit: the form's description in the schema, and the settings a re-run carries. Both are read
 * whole or not at all: the kit goes back to the server as a whole, so a half-read one must never be sent. Damaged
 * settings throw Malformed; a damaged description costs the page only its kit section.
 */
import { bad, bool, listOf, Malformed, nullable, num, obj, oneOf, str } from "./guardPrimitives";
import type { KitCell, KitColumn, KitFieldSpec, KitForm, KitFormSchema, KitLimits, KitListSpec,
  KitTableSpec, Schema } from "./types";

const nullableNum = nullable(num);

function cell(raw: unknown): KitCell {
  return raw === null || typeof raw === "string" ? raw : num(raw);
}

function eachValue(raw: unknown, check: (value: unknown) => unknown): void {
  Object.values(obj(raw)).forEach(check);
}

/** Checks the kit and returns it as it came, not a copy: what the server sent is what it gets back. */
export function kitForm(raw: unknown): KitForm {
  const o = obj(raw);
  eachValue(o.values, nullableNum);
  for (const rows of [o.sheets, o.tubes]) listOf(obj)(rows).forEach((row) => eachValue(row, cell));
  str(o.rods);
  str(o.dbox);
  return o as unknown as KitForm;
}

function field(raw: unknown): KitFieldSpec {
  const o = obj(raw);
  return { key: str(o.key), label: str(o.label), help: str(o.help), min: nullableNum(o.min), max: nullableNum(o.max),
    min_exclusive: bool(o.min_exclusive), whole: bool(o.whole) };
}

function column(raw: unknown): KitColumn {
  const o = obj(raw);
  return { name: str(o.name), kind: oneOf(["text", "number"] as const)(o.kind) };
}

function table(raw: unknown): KitTableSpec {
  const o = obj(raw);
  return { key: oneOf(["sheets", "tubes"] as const)(o.key), title: str(o.title), help: str(o.help),
    columns: listOf(column)(o.columns) };
}

function list(raw: unknown): KitListSpec {
  const o = obj(raw);
  return { key: oneOf(["rods", "dbox"] as const)(o.key), label: str(o.label), help: str(o.help) };
}

function limits(raw: unknown): KitLimits {
  const o = obj(raw);
  return { cell_chars: num(o.cell_chars), list_chars: num(o.list_chars), table_rows: num(o.table_rows) };
}

function formSchema(raw: unknown): KitFormSchema {
  const o = obj(raw);
  const form = { caption: str(o.caption), advanced_title: str(o.advanced_title),
    advanced_caption: str(o.advanced_caption),
    core: listOf(field)(o.core), advanced: listOf(field)(o.advanced), tables: listOf(table)(o.tables),
    lists: listOf(list)(o.lists), limits: limits(o.limits), defaults: kitForm(o.defaults) };
  // A setting without a default would start blank, and so block Design on a sheet nobody touched.
  const hasDefault = ({ key }: KitFieldSpec): boolean => typeof form.defaults.values[key] === "number";
  return [...form.core, ...form.advanced].every(hasDefault) ? form : bad();
}

/** The form's description, or null with the reason: an older server sends none, or what came is damaged. */
export function readKitFormSchema(raw: unknown): Pick<Schema["fabrication"], "form" | "is_form_damaged"> {
  if (raw === undefined || raw === null) return { form: null, is_form_damaged: false };
  try {
    return { form: formSchema(raw), is_form_damaged: false };
  } catch (error) {
    if (!(error instanceof Malformed)) throw error;
    return { form: null, is_form_damaged: true };
  }
}
