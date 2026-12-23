/**
 * What the server found wrong with a re-run's sheet: every problem in its own words, each held at the part of the sheet
 * its label names, so that the list and the marks drop it together once that part changes.
 */
import type { KitFormSchema } from "../api/types";
import { fieldFor } from "../app/serverFieldErrors";
import { followKit, KIT_ERROR_PREFIX, type ServerKitError, splitKitErrors } from "../app/serverKitErrors";
import { fieldsRead } from "../sheet/sheetRules";
import { isSameSheet, type RerunState } from "./rerunState";

/** The parts of a re-run whose fields have a key and a label. */
type FieldPart = "values" | "assumptions" | "knobs";
interface LabelledField {
  key: string;
  label: string;
}

export interface ProblemFields extends Record<FieldPart, readonly LabelledField[]> {
  /** Null when the schema has no kit form: a kit problem is then only listed, as it is when the sheet has no kit. */
  kitForm: KitFormSchema | null;
}

type Place = { kind: "field"; part: FieldPart; key: string; message: string } | { kind: "kit"; error: ServerKitError }
  | { kind: "sheet" };

export interface ServerProblem {
  /** The server's sentence, whole. */
  text: string;
  place: Place;
}

const PARTS: readonly FieldPart[] = ["values", "assumptions", "knobs"];
const WHOLE_SHEET: Place = { kind: "sheet" };

function placeOf(text: string, fields: ProblemFields, sent: RerunState): Place {
  if (text.startsWith(KIT_ERROR_PREFIX)) {
    const { kitForm } = fields;
    const [error] = kitForm === null || sent.kit === null ? [] : splitKitErrors([text], kitForm, sent.kit);
    return error === undefined ? WHOLE_SHEET : { kind: "kit", error };
  }
  const found = fieldFor(text, PARTS.flatMap((part) => fields[part].map(({ key, label }) => ({ part, key, label }))));
  if (found === null) return WHOLE_SHEET;
  const { field: { part, key }, message } = found;
  return { kind: "field", part, key, message };
}

/** `sent` is the sheet the server refused. */
export function placeProblems(details: readonly string[], fields: ProblemFields, sent: RerunState): ServerProblem[] {
  return details.map((text) => ({ text, place: placeOf(text, fields, sent) }));
}

function followPlace(place: Place, before: RerunState, after: RerunState): Place | null {
  switch (place.kind) {
    case "field": {
      const { part, key, message } = place;
      const read = part === "values" ? fieldsRead(key, message) : [key];
      return read.every((name) => Object.is(before[part][name], after[part][name])) ? place : null;
    }
    case "kit": {
      if (before.kit === null || after.kit === null) return null;
      const [error] = followKit([place.error], before.kit, after.kit);
      return error === undefined ? null : { kind: "kit", error };
    }
    case "sheet": // it may be about anything on it
      return isSameSheet(before, after) ? place : null;
  }
}

/** The problems that still stand after an edit. */
export function followProblems(problems: readonly ServerProblem[], before: RerunState,
  after: RerunState): readonly ServerProblem[] {
  return problems.flatMap(({ text, place }) => {
    const now = followPlace(place, before, after);
    return now === null ? [] : [{ text, place: now }];
  });
}

/** The marks of one part's fields, by key; several about one field are joined. */
export function problemErrors(problems: readonly ServerProblem[], part: FieldPart): ReadonlyMap<string, string> {
  return problems.reduce<ReadonlyMap<string, string>>((marks, { place }) => {
    if (place.kind !== "field" || place.part !== part) return marks;
    const before = marks.get(place.key);
    return new Map([...marks, [place.key, before === undefined ? place.message : `${before}; ${place.message}`]]);
  }, new Map());
}

export function kitProblems(problems: readonly ServerProblem[]): ServerKitError[] {
  return problems.flatMap(({ place }) => (place.kind === "kit" ? [place.error] : []));
}
