/**
 * Guards for the laser kit: the form's description in the schema, and the settings a re-run carries. Both are strict
 * (they throw Malformed): the kit goes back to the server as a whole, so a half-read one must never be sent.
 */
import { bool, listOf, nullable, num, obj, oneOf, str } from "./guardPrimitives";
import type { KitCell, KitColumn, KitFieldSpec, KitForm, KitFormSchema, KitListSpec, KitTableSpec } from "./types";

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

/** The form's description; null for an older server, which sends none (its sheet then has no kit section). */
export function kitFormSchema(raw: unknown): KitFormSchema | null {
  if (raw === undefined || raw === null) return null;
  const o = obj(raw);
  return { caption: str(o.caption), advanced_title: str(o.advanced_title), advanced_caption: str(o.advanced_caption),
    core: listOf(field)(o.core), advanced: listOf(field)(o.advanced), tables: listOf(table)(o.tables),
    lists: listOf(list)(o.lists), defaults: kitForm(o.defaults) };
}
