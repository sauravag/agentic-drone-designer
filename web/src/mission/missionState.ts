import type { FieldValue, KitForm, Origin, ParseChip, ParseResponse, Reference, Schema } from "../api/types";
import { asItRuns } from "../sheet/sheetModel";

/** One field's change in a hand edit, with everything Undo needs to put the field back exactly. */
export interface EditChange {
  key: string;
  from: FieldValue;
  to: FieldValue;
  fromOrigin: Origin;
  /** The id of the write (edit, parse, reference or defaults entry) that set `from`; null if none did. */
  fromWriter: number | null;
  /** The parse that gave `from` when `fromOrigin` is `chat`; otherwise null. */
  fromChatParse: number | null;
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
  /** Which parse gave a field its chat value. Present exactly for the fields whose origin is `chat`. */
  chatParse: Record<string, number>;
  /** The id of the last write to each field (an edit, parse, reference or defaults id); absent at the start. */
  writers: Record<string, number>;
  thread: ThreadEntry[];
  parseNotes: ParseNote[];
  assumptions: Record<string, number | null>;
  assumptionDefaults: Record<string, number>;
  /** The laser kit settings; both are null when the schema has no kit form. */
  kit: KitForm | null;
  kitDefaults: KitForm | null;
  /** Numbers both thread entries and parses, so every id is unique. */
  nextId: number;
  /** What is typed in the describe box and not sent yet: it outlives the results screen, and New design clears it. */
  describeText: string;
}

export type MissionAction =
  | { type: "newDesign" }
  | { type: "setDescribeText"; text: string }
  | { type: "applyDefaults" }
  | { type: "applyReference"; reference: Reference }
  | { type: "userMessage"; text: string }
  | { type: "applyParse"; response: ParseResponse; knownKeys: ReadonlySet<string> }
  | { type: "edit"; changes: Record<string, FieldValue> }
  | { type: "undo"; entryId: number }
  | { type: "agentMessage"; text: string }
  | { type: "error"; message: string; details?: string[] }
  | { type: "setAssumption"; key: string; value: number | null }
  | { type: "resetAssumptions" }
  | { type: "setKit"; kit: KitForm }
  | { type: "resetKit" };

const FIRST_ID = 1;

/** Distributive Omit, so each thread entry variant keeps its own fields. */
type EntryBody = ThreadEntry extends infer E ? (E extends ThreadEntry ? Omit<E, "id"> : never) : never;

function assumptionDefaultsOf(schema: Schema): Record<string, number> {
  return Object.fromEntries(schema.assumptions.groups.flatMap((g) => g.fields.map((f) => [f.key, f.default])));
}

export function initMission(schema: Schema): MissionState {
  const assumptionDefaults = assumptionDefaultsOf(schema);
  const kitDefaults = schema.fabrication.form?.defaults ?? null;
  return {
    defaults: { ...schema.defaults },
    values: { ...schema.defaults },
    origins: Object.fromEntries(Object.keys(schema.defaults).map((k) => [k, "default" as const])),
    chatParse: {},
    writers: {},
    thread: [],
    parseNotes: [],
    assumptions: { ...assumptionDefaults },
    assumptionDefaults,
    kit: kitDefaults,
    kitDefaults,
    nextId: FIRST_ID,
    describeText: "",
  };
}

/** A copy of `record` with each key set to its number, or removed where the number is null. */
function withNumbers(record: Record<string, number>, updates: ReadonlyArray<[string, number | null]>): Record<string, number> {
  const removed = new Set(updates.filter(([, v]) => v === null).map(([k]) => k));
  const kept = Object.entries(record).filter(([k]) => !removed.has(k));
  const set = updates.filter((u): u is [string, number] => u[1] !== null);
  return Object.fromEntries([...kept, ...set]);
}

/**
 * Writes fields with one origin and one writer id. A `chat` write records its parse; any other
 * write drops the field's parse link.
 */
function writeFields(
  state: MissionState,
  fields: ReadonlyArray<[string, FieldValue]>,
  origin: Origin,
  writerId: number,
): MissionState {
  const keys = fields.map(([k]) => k);
  const parseId = origin === "chat" ? writerId : null;
  return {
    ...state,
    values: { ...state.values, ...Object.fromEntries(fields) },
    origins: { ...state.origins, ...Object.fromEntries(keys.map((k) => [k, origin])) },
    chatParse: withNumbers(state.chatParse, keys.map((k) => [k, parseId])),
    writers: withNumbers(state.writers, keys.map((k) => [k, writerId])),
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
    origins: Object.fromEntries(Object.keys(state.defaults).map((k) => [k, "default" as const])),
    chatParse: {},
    writers: {},
    thread: [],
    parseNotes: [],
    assumptions: { ...state.assumptionDefaults },
    kit: state.kitDefaults,
    describeText: "",
  };
}

function applyDefaults(state: MissionState): MissionState {
  const reset = writeFields(state, Object.entries(state.defaults), "default", state.nextId);
  return post(reset, { kind: "defaults" });
}

function applyReference(state: MissionState, reference: Reference): MissionState {
  const known = Object.entries(reference.requirements).filter(([k]) => Object.hasOwn(state.defaults, k));
  return post(writeFields(state, known, "reference", state.nextId), { kind: "reference", name: reference.name });
}

function applyParse(state: MissionState, response: ParseResponse, knownKeys: ReadonlySet<string>): MissionState {
  const parseId = state.nextId;
  const stated = Object.entries(response.fields).filter(([k]) => knownKeys.has(k))
    .map(([k, value]): [string, FieldValue] => [k, asItRuns(k, value, state.defaults[k])]);
  const notes = response.notes.map((text, i) => ({ text, fields: [...(response.note_fields[i] ?? [])], parseId }));
  const filled: MissionState = {
    ...writeFields(state, stated, "chat", parseId),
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

/** Keys outside the schema are ignored, as `setAssumption` ignores unknown assumptions. */
function edit(state: MissionState, changes: Record<string, FieldValue>): MissionState {
  const changed: EditChange[] = Object.entries(changes)
    .filter(([key, to]) => Object.hasOwn(state.defaults, key) && !Object.is(state.values[key], to))
    .map(([key, to]) => ({
      key,
      from: state.values[key] ?? null,
      to,
      fromOrigin: state.origins[key] ?? "default",
      fromWriter: state.writers[key] ?? null,
      fromChatParse: state.chatParse[key] ?? null,
    }));
  if (changed.length === 0) return state;
  const applied = writeFields(state, changed.map((c) => [c.key, c.to]), "user", state.nextId);
  return post(applied, { kind: "edit", changes: changed, undone: false });
}

function findEdit(state: MissionState, entryId: number): EditEntry | undefined {
  const entry = state.thread.find((e) => e.id === entryId);
  return entry?.kind === "edit" ? entry : undefined;
}

/**
 * An edit can be undone while it is still the last write to every field it changed. A later write
 * that happens to put the same value back does not revive an older edit's Undo.
 */
export function canUndo(state: MissionState, entryId: number): boolean {
  const entry = findEdit(state, entryId);
  if (entry === undefined || entry.undone) return false;
  return entry.changes.every((c) => state.writers[c.key] === entryId
    && Object.is(state.values[c.key], c.to) && state.origins[c.key] === "user");
}

/** Puts each field back exactly: value, origin, its parse link and its previous writer. */
function undo(state: MissionState, entryId: number): MissionState {
  const entry = findEdit(state, entryId);
  if (entry === undefined || !canUndo(state, entryId)) return state;
  const { changes } = entry;
  return {
    ...state,
    values: { ...state.values, ...Object.fromEntries(changes.map((c) => [c.key, c.from])) },
    origins: { ...state.origins, ...Object.fromEntries(changes.map((c) => [c.key, c.fromOrigin])) },
    chatParse: withNumbers(state.chatParse, changes.map((c) => [c.key, c.fromChatParse])),
    writers: withNumbers(state.writers, changes.map((c) => [c.key, c.fromWriter])),
    thread: state.thread.map((e) => (e.id === entryId ? { ...entry, undone: true } : e)),
  };
}

function setAssumption(state: MissionState, key: string, value: number | null): MissionState {
  if (!Object.hasOwn(state.assumptionDefaults, key)) return state;
  return { ...state, assumptions: { ...state.assumptions, [key]: value } };
}

export function missionReducer(state: MissionState, action: MissionAction): MissionState {
  switch (action.type) {
    case "newDesign":
      return newDesign(state);
    case "setDescribeText":
      return { ...state, describeText: action.text };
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
    case "setKit":
      return state.kitDefaults === null ? state : { ...state, kit: action.kit };
    case "resetKit":
      return { ...state, kit: state.kitDefaults };
  }
}
