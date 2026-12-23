/**
 * A re-run being edited: its own copy of the mission sheet, starting from the server's draft, and the review of it.
 * Every edit drops the review, so only a change that was reviewed as it stands can be run.
 */
import * as rerunClient from "../api/rerunClient";
import type {
  FieldValue, KitForm, KnobField, RerunBody, RerunDraft, RerunReview, ReviewBody, RunDepth,
} from "../api/types";
import { assumptionError, type AssumptionField } from "../sheet/assumptionModel";

export interface RerunState {
  draft: RerunDraft;
  values: Record<string, FieldValue>;
  assumptions: Record<string, number | null>;
  kit: KitForm;
  /** The draft's knobs by key; null is a blank box. */
  knobs: Record<string, number | null>;
  /** The user's choice for a run that records none; null when the run records its own, or none can run here. */
  depth: RunDepth | null;
  /** The server's review of exactly this sheet, or null when it has not been reviewed. */
  review: RerunReview | null;
}

export type RerunAction =
  | { type: "edit"; changes: Record<string, FieldValue> }
  | { type: "setAssumption"; key: string; value: number | null }
  | { type: "resetAssumptions" }
  | { type: "setKit"; kit: KitForm }
  | { type: "resetKit" }
  | { type: "setKnob"; key: string; value: number | null }
  | { type: "setDepth"; depth: RunDepth }
  /** `sent` is the state the review was asked for: the answer is dropped when the sheet was edited meanwhile. */
  | { type: "reviewed"; review: RerunReview; sent: RerunState }
  | { type: "editValues" };

export function initRerun(draft: RerunDraft, defaultDepth: RunDepth | null): RerunState {
  return {
    draft,
    values: draft.sheet.requirements,
    assumptions: draft.sheet.design_assumptions,
    kit: draft.sheet.kit,
    knobs: Object.fromEntries(draft.knobs.map(({ key, value }) => [key, value])),
    depth: draft.depth.recorded === null ? defaultDepth : null,
    review: draft.review,
  };
}

/** The values that `changes` moves: fields of `current`, not locked, given another value. */
function moved<T>(state: RerunState, current: Record<string, T>, changes: Record<string, T>): Record<string, T> | null {
  const entries = Object.entries(changes).filter(([key, value]) => Object.hasOwn(current, key)
    && !Object.hasOwn(state.draft.locked, key) && !Object.is(current[key], value));
  return entries.length === 0 ? null : { ...current, ...Object.fromEntries(entries) };
}

/** `state` with the edit and without its review; `state` itself when nothing moved. */
function edited<K extends "values" | "assumptions" | "knobs">(state: RerunState, part: K,
  next: RerunState[K] | null): RerunState {
  return next === null ? state : { ...state, [part]: next, review: null };
}

/** Whether nothing on the sheet moved between the two; the depth and the review are not on it. */
export function isSameSheet(a: RerunState, b: RerunState): boolean {
  return a.draft === b.draft && a.values === b.values && a.assumptions === b.assumptions && a.kit === b.kit
    && a.knobs === b.knobs;
}

export function rerunReducer(state: RerunState, action: RerunAction): RerunState {
  const { draft } = state;
  switch (action.type) {
    case "edit":
      return edited(state, "values", moved(state, state.values, action.changes));
    case "setAssumption":
      return edited(state, "assumptions", moved(state, state.assumptions, { [action.key]: action.value }));
    case "setKnob":
      return edited(state, "knobs", moved(state, state.knobs, { [action.key]: action.value }));
    case "resetAssumptions":
      return { ...state, assumptions: draft.run.design_assumptions, review: null };
    case "setKit":
      return { ...state, kit: action.kit, review: null };
    case "resetKit":
      return { ...state, kit: draft.run.kit, review: null };
    case "setDepth": // a re-run keeps the depth its run records
      return draft.depth.recorded === null ? { ...state, depth: action.depth, review: null } : state;
    case "reviewed":
      return isSameSheet(state, action.sent) ? { ...state, review: action.review } : state;
    case "editValues":
      return { ...state, review: null };
  }
}

/** A knob as an assumption, so one set of bound checks and words serves both. */
export function knobField({ key, label, min, max }: KnobField): AssumptionField {
  return { key, label, min, max, minExclusive: false, maxExclusive: false };
}

/** Whether the review would list the knob: another value than the one the run started from. */
export const isKnobChanged = (knob: KnobField, value: number | null): boolean => value !== knob.run_value;

/** What is wrong with the knobs, by key: a blank one, or one out of its bounds. */
export function knobErrors({ draft, knobs }: RerunState): ReadonlyMap<string, string> {
  return new Map(draft.knobs.flatMap((knob) => {
    const error = assumptionError(knobField(knob), knobs[knob.key] ?? null);
    return error === null ? [] : [[knob.key, error] as const];
  }));
}

export function reviewBody({ draft, values, assumptions, knobs, kit }: RerunState): ReviewBody {
  return rerunClient.reviewBody(draft, { requirements: values, design_assumptions: assumptions, knobs, kit });
}

/** The reviewed change and kit, as the server returned them. Call it only while a review stands. */
export function rerunBody({ draft, review, depth }: RerunState): RerunBody {
  if (review === null) throw new Error("A re-run needs its review first.");
  return rerunClient.rerunBody(draft, review, depth);
}
