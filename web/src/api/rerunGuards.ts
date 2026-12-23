/**
 * Guards for the re-run draft and its review. Strict: any missing or wrong part is a bad response, because a half-read
 * draft must never be reviewed or run. These two are the only places that make a DraftChange, a ReviewedChange and a
 * ReviewedKit; each is the server's own object, untouched.
 */
import { bad, isObject, listOf, nullable, num, obj, oneOf, orBadResponse, recordOf, str } from "./guardPrimitives";
import { RUN_DEPTHS, defaultValue } from "./guards";
import { kitForm } from "./kitGuards";
import type { DataTable, DraftChange, KitForm, KnobField, RerunDepth, RerunDraft, RerunReview, RerunSheet, RerunSource,
  ReviewedChange, ReviewedKit } from "./types";

const rerunSource = oneOf<RerunSource>(["manual", "option", "chat"]);

function sheetValues(raw: unknown): RerunSheet {
  const o = obj(raw);
  return { requirements: recordOf(defaultValue)(o.requirements), design_assumptions: recordOf(num)(o.design_assumptions),
    kit: nullable(kitForm)(o.kit) };
}

function hasSameKeys(a: object, b: object): boolean {
  const keys = Object.keys(a);
  return keys.length === Object.keys(b).length && keys.every((key) => Object.hasOwn(b, key));
}

function hasSameSettings(a: KitForm | null, b: KitForm | null): boolean {
  return a === null || b === null ? a === b : hasSameKeys(a.values, b.values);
}

/** The review reads a value the sheet left out as blank, so the draft's sheet must hold every key of the run's. */
function isWhole(sheet: RerunSheet, run: RerunSheet): boolean {
  return hasSameKeys(sheet.requirements, run.requirements) && hasSameKeys(sheet.design_assumptions, run.design_assumptions)
    && hasSameSettings(sheet.kit, run.kit);
}

function knob(raw: unknown): KnobField {
  const o = obj(raw);
  return { key: str(o.key), label: str(o.label), min: num(o.min), max: num(o.max), run_value: num(o.run_value),
    value: num(o.value) };
}

function depth(raw: unknown): RerunDepth {
  const o = obj(raw);
  return { recorded: nullable(oneOf(RUN_DEPTHS))(o.recorded), text: str(o.text), problem: nullable(str)(o.problem) };
}

/** The rows as they came: unlike a results table, a short row is refused, not padded, so no change is shown blank. */
function reviewRows(raw: unknown): DataTable {
  const o = obj(raw);
  const columns = listOf(str)(o.columns);
  const rows = listOf(listOf(str))(o.rows);
  return rows.every((row) => row.length === columns.length) ? { columns, rows } : bad();
}

function review(raw: unknown): RerunReview {
  const o = obj(raw);
  return { rows: reviewRows(o.rows), caption: str(o.caption), change: obj(o.change) as ReviewedChange,
    kit: nullable(kitForm)(o.kit) as ReviewedKit | null };
}

function draft(raw: unknown): RerunDraft {
  const o = obj(raw);
  const source = rerunSource(o.source);
  const run = sheetValues(o.run);
  const sheet = sheetValues(o.sheet);
  if (!isWhole(sheet, run)) bad();
  if ((source === "manual") !== (o.change === null)) bad(); // an edit has no proposed change, a proposal has one
  if (o.change !== null && !isObject(o.change)) bad();
  return { run_id: str(o.run_id), source, change: o.change as DraftChange | null, run, sheet, knobs: listOf(knob)(o.knobs),
    locked: recordOf(str)(o.locked), assumptions_note: nullable(str)(o.assumptions_note),
    kit_note: nullable(str)(o.kit_note), depth: depth(o.depth),
    review: nullable(review)(o.review), problems: listOf(str)(o.problems) };
}

export function asRerunDraft(raw: unknown): RerunDraft {
  return orBadResponse(() => draft(raw));
}

export function asRerunReview(raw: unknown): RerunReview {
  return orBadResponse(() => review(raw));
}
