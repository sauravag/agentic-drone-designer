import type { KitForm, RunDepth, RunRequestBody } from "../api/types";
import { effectiveOrigins } from "../sheet/arkStack";
import { changedKitCount, isKitChanged } from "../sheet/kitModel";
import type { MissionState, ParseNote } from "./missionState";

/** Mirrors the API's `PARSE_NOTES_MAX` (`src/api/run_service.py`). */
export const PARSE_NOTES_MAX = 20;

function isFromParse(state: MissionState, key: string, parseId: number): boolean {
  return state.origins[key] === "chat" && state.chatParse[key] === parseId;
}

/**
 * The Phase 1 ruling: a note about fields goes while every one of them still holds the value its
 * parse wrote; a general note goes while some field from its parse still does.
 */
function stillDescribesSheet(state: MissionState, note: ParseNote): boolean {
  if (note.fields.length > 0) return note.fields.every((f) => isFromParse(state, f, note.parseId));
  return Object.keys(state.origins).some((k) => isFromParse(state, k, note.parseId));
}

export function notesToSend(state: MissionState): string[] {
  const texts = state.parseNotes.filter((n) => stillDescribesSheet(state, n)).map((n) => n.text);
  return [...new Set(texts)].slice(0, PARSE_NOTES_MAX);
}

export function runSource(state: MissionState): "description" | "form" {
  return Object.values(state.origins).includes("chat") ? "description" : "form";
}

export function fieldsSetCount(state: MissionState): number {
  return Object.values(effectiveOrigins(state.origins, state.values)).filter((o) => o !== "default").length;
}

function isAssumptionChanged(state: MissionState, key: string): boolean {
  return !Object.is(state.assumptions[key], state.assumptionDefaults[key]);
}

/** Everything on the sheet that is not at its default: the fields, the assumptions and the parts of the laser kit. */
export function changedCount(state: MissionState): number {
  const { kit, kitDefaults, assumptionDefaults } = state;
  const assumptions = Object.keys(assumptionDefaults).filter((key) => isAssumptionChanged(state, key)).length;
  const kitParts = kit === null || kitDefaults === null ? 0 : changedKitCount(kit, kitDefaults);
  return fieldsSetCount(state) + assumptions + kitParts;
}

/** True while every design assumption still holds its default (a blank one does not). */
export function assumptionsAtDefault(state: MissionState): boolean {
  return !Object.keys(state.assumptionDefaults).some((key) => isAssumptionChanged(state, key));
}

/**
 * Every assumption, or `null` when all are at their defaults. Call it only once the assumptions are
 * valid: a blank value is a programming error here, never silently replaced by its default.
 */
export function changedAssumptions(state: MissionState): Record<string, number> | null {
  if (assumptionsAtDefault(state)) return null;
  const keys = Object.keys(state.assumptionDefaults);
  return Object.fromEntries(keys.map((k) => {
    const value = state.assumptions[k];
    if (typeof value !== "number") throw new Error(`Assumption ${k} has no value; validate before starting a run.`);
    return [k, value];
  }));
}

/** The kit settings when they differ from the defaults, else `null` (also when the schema has no kit form). */
export function changedKit(state: MissionState): KitForm | null {
  const { kit, kitDefaults } = state;
  return kit !== null && kitDefaults !== null && isKitChanged(kit, kitDefaults) ? kit : null;
}

export function kitAtDefault(state: MissionState): boolean {
  return changedKit(state) === null;
}

/**
 * The sheet as it stands is what is sent, never a re-parse (spec decision 4).
 *
 * Callers must first check that `sheetErrors` is empty and that every assumption is valid: a blank
 * assumption makes this throw (via `changedAssumptions`) rather than send a value nobody chose.
 * Task 11 keeps "Design aircraft" disabled while anything is invalid, so the UI never reaches the throw.
 */
export function buildRunRequest(state: MissionState, depth: RunDepth): RunRequestBody {
  const body: RunRequestBody = {
    requirements: state.values,
    depth,
    parse_notes: notesToSend(state),
    source: runSource(state),
  };
  const assumptions = changedAssumptions(state);
  const kit = changedKit(state);
  return { ...body, ...(assumptions !== null && { design_assumptions: assumptions }), ...(kit !== null && { kit }) };
}
