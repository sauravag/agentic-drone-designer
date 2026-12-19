import type { FieldValue, Origin, ParseChip, ParseResponse, Reference, Schema } from "../api/types";

/** One field's change in a hand edit, with what Undo puts back. */
export interface EditChange {
  key: string;
  from: FieldValue;
  to: FieldValue;
  fromOrigin: Origin;
}

export type ThreadEntry =
  | { id: number; kind: "user"; text: string }
  | { id: number; kind: "understood"; chips: ParseChip[]; notes: string[] }
  | { id: number; kind: "agent"; text: string }
  | { id: number; kind: "edit"; changes: EditChange[]; undone: boolean }
  | { id: number; kind: "reference"; name: string }
  | { id: number; kind: "defaults" }
  | { id: number; kind: "error"; message: string; details: string[] };

type EditEntry = Extract<ThreadEntry, { kind: "edit" }>;

/** A note from one parse, with the sheet fields it is about (empty for a general note). */
export interface ParseNote {
  text: string;
  fields: string[];
  parseId: number;
}

export interface MissionState {
  defaults: Record<string, FieldValue>;
  values: Record<string, FieldValue>;
  origins: Record<string, Origin>;
  /** Which parse gave a field its chat value. Only meaningful while that field's origin is `chat`. */
  chatParse: Record<string, number>;
  thread: ThreadEntry[];
  parseNotes: ParseNote[];
  assumptions: Record<string, number | null>;
  assumptionDefaults: Record<string, number>;
  /** Numbers both thread entries and parses, so every id is unique. */
  nextId: number;
}

export type MissionAction =
  | { type: "newDesign" }
  | { type: "applyDefaults" }
  | { type: "applyReference"; reference: Reference }
  | { type: "userMessage"; text: string }
  | { type: "applyParse"; response: ParseResponse; knownKeys: ReadonlySet<string> }
  | { type: "edit"; changes: Record<string, FieldValue> }
  | { type: "undo"; entryId: number }
  | { type: "agentMessage"; text: string }
  | { type: "error"; message: string; details?: string[] }
  | { type: "setAssumption"; key: string; value: number | null }
  | { type: "resetAssumptions" };

const FIRST_ID = 1;

/** Distributive Omit, so each thread entry variant keeps its own fields. */
type EntryBody = ThreadEntry extends infer E ? (E extends ThreadEntry ? Omit<E, "id"> : never) : never;

function allOrigins(keys: readonly string[], origin: Origin): Record<string, Origin> {
  return Object.fromEntries(keys.map((k) => [k, origin]));
}

function assumptionDefaultsOf(schema: Schema): Record<string, number> {
  return Object.fromEntries(schema.assumptions.groups.flatMap((g) => g.fields.map((f) => [f.key, f.default])));
}

export function initMission(schema: Schema): MissionState {
  const assumptionDefaults = assumptionDefaultsOf(schema);
  return {
    defaults: { ...schema.defaults },
    values: { ...schema.defaults },
    origins: allOrigins(Object.keys(schema.defaults), "default"),
    chatParse: {},
    thread: [],
    parseNotes: [],
    assumptions: { ...assumptionDefaults },
    assumptionDefaults,
    nextId: FIRST_ID,
  };
}

/** Appends entries in order, each taking the next id. */
function post(state: MissionState, ...bodies: EntryBody[]): MissionState {
  const entries = bodies.map((body, i) => ({ ...body, id: state.nextId + i }) as ThreadEntry);
  return { ...state, thread: [...state.thread, ...entries], nextId: state.nextId + entries.length };
}

function newDesign(state: MissionState): MissionState {
  return {
    ...state,
    values: { ...state.defaults },
    origins: allOrigins(Object.keys(state.defaults), "default"),
    chatParse: {},
    thread: [],
    parseNotes: [],
    assumptions: { ...state.assumptionDefaults },
  };
}

function applyDefaults(state: MissionState): MissionState {
  const reset: MissionState = {
    ...state,
    values: { ...state.defaults },
    origins: allOrigins(Object.keys(state.defaults), "default"),
  };
  return post(reset, { kind: "defaults" });
}

function applyReference(state: MissionState, reference: Reference): MissionState {
  const keys = Object.keys(reference.requirements);
  const filled: MissionState = {
    ...state,
    values: { ...state.values, ...reference.requirements },
    origins: { ...state.origins, ...allOrigins(keys, "reference") },
  };
  return post(filled, { kind: "reference", name: reference.name });
}

function applyParse(state: MissionState, response: ParseResponse, knownKeys: ReadonlySet<string>): MissionState {
  const parseId = state.nextId;
  const stated = Object.entries(response.fields).filter(([k]) => knownKeys.has(k));
  const notes = response.notes.map((text, i) => ({ text, fields: [...(response.note_fields[i] ?? [])], parseId }));
  const filled: MissionState = {
    ...state,
    values: { ...state.values, ...Object.fromEntries(stated) },
    origins: { ...state.origins, ...allOrigins(stated.map(([k]) => k), "chat") },
    chatParse: { ...state.chatParse, ...Object.fromEntries(stated.map(([k]) => [k, parseId])) },
    parseNotes: [...state.parseNotes, ...notes],
    nextId: parseId + 1,
  };
  const bodies: EntryBody[] = [];
  if (response.chips.length > 0 || response.notes.length > 0) {
    bodies.push({ kind: "understood", chips: [...response.chips], notes: [...response.notes] });
  }
  if (response.clarification !== null) bodies.push({ kind: "agent", text: response.clarification });
  return post(filled, ...bodies);
}

function edit(state: MissionState, changes: Record<string, FieldValue>): MissionState {
  const changed: EditChange[] = Object.entries(changes)
    .filter(([key, to]) => !Object.is(state.values[key], to))
    .map(([key, to]) => ({ key, from: state.values[key] ?? null, to, fromOrigin: state.origins[key] ?? "default" }));
  if (changed.length === 0) return state;
  const applied: MissionState = {
    ...state,
    values: { ...state.values, ...Object.fromEntries(changed.map((c) => [c.key, c.to])) },
    origins: { ...state.origins, ...allOrigins(changed.map((c) => c.key), "user") },
  };
  return post(applied, { kind: "edit", changes: changed, undone: false });
}

function findEdit(state: MissionState, entryId: number): EditEntry | undefined {
  const entry = state.thread.find((e) => e.id === entryId);
  return entry?.kind === "edit" ? entry : undefined;
}

/** An edit can be undone while every field it changed still holds its new value as a hand edit. */
export function canUndo(state: MissionState, entryId: number): boolean {
  const entry = findEdit(state, entryId);
  if (entry === undefined || entry.undone) return false;
  return entry.changes.every((c) => Object.is(state.values[c.key], c.to) && state.origins[c.key] === "user");
}

/**
 * Puts each change's old value and origin back. `chatParse` is left alone on edit, so a field that
 * returns to `chat` here is again tied to the parse that wrote it, and that parse's notes travel again.
 */
function undo(state: MissionState, entryId: number): MissionState {
  const entry = findEdit(state, entryId);
  if (entry === undefined || !canUndo(state, entryId)) return state;
  return {
    ...state,
    values: { ...state.values, ...Object.fromEntries(entry.changes.map((c) => [c.key, c.from])) },
    origins: { ...state.origins, ...Object.fromEntries(entry.changes.map((c) => [c.key, c.fromOrigin])) },
    thread: state.thread.map((e) => (e.id === entryId ? { ...entry, undone: true } : e)),
  };
}

function setAssumption(state: MissionState, key: string, value: number | null): MissionState {
  if (!(key in state.assumptionDefaults)) return state;
  return { ...state, assumptions: { ...state.assumptions, [key]: value } };
}

export function missionReducer(state: MissionState, action: MissionAction): MissionState {
  switch (action.type) {
    case "newDesign":
      return newDesign(state);
    case "applyDefaults":
      return applyDefaults(state);
    case "applyReference":
      return applyReference(state, action.reference);
    case "userMessage":
      return post(state, { kind: "user", text: action.text });
    case "applyParse":
      return applyParse(state, action.response, action.knownKeys);
    case "edit":
      return edit(state, action.changes);
    case "undo":
      return undo(state, action.entryId);
    case "agentMessage":
      return post(state, { kind: "agent", text: action.text });
    case "error":
      return post(state, { kind: "error", message: action.message, details: [...(action.details ?? [])] });
    case "setAssumption":
      return setAssumption(state, action.key, action.value);
    case "resetAssumptions":
      return { ...state, assumptions: { ...state.assumptionDefaults } };
  }
}
