/**
 * Guards for the job event stream. They tolerate an older and a newer server:
 * - an unknown event kind, and unknown keys, are dropped;
 * - a missing new key takes its default (`steps: []`, `card: null`, `status_label: status`, `elapsed_s: null`);
 * - a list or object where a string belongs drops only that step, line or card;
 * - a malformed terminal event becomes an `error` outcome with BAD_RESPONSE_MESSAGE, so the view never waits.
 *
 * `readStreamMessage` also reports the message's own `seq`, even when the message itself is dropped, so the
 * stream reader can advance past a message it does not understand instead of reconnecting forever.
 */
import { ApiRequestError, BAD_RESPONSE_MESSAGE } from "./client";
import type {
  ActiveJob,
  CardTone,
  ClockReading,
  JobEvent,
  PlannedStep,
  RunStatusBody,
  SseMessage,
  StageCard,
  StageCardLine,
  TerminalEvent,
} from "./types";

/** What one SSE message turned into. `seq` is its valid integer id, or null (no id, or an id that is not one). */
export interface StreamRead {
  item: JobEvent | ClockReading | null;
  seq: number | null;
}

type Json = Record<string, unknown>;

class Malformed extends Error {}

const CARD_TONES: readonly CardTone[] = ["ok", "fail", "info"];
const ACTIVE_STATES: readonly ActiveJob["state"][] = ["queued", "running"];
/** The seq of a terminal event whose id is unreadable: later than any real event, so it always applies. */
export const BAD_TERMINAL_SEQ = Number.MAX_SAFE_INTEGER;
const MAX_LOGGED_KIND_CHARS = 80;
const warnedKinds = new Set<string>();
/** An id is canonical decimal digits, as the server writes it: "007" is not seq 7. */
const SEQ_TEXT = /^(0|[1-9]\d*)$/;

function bad(): never {
  throw new Malformed();
}

function obj(raw: unknown): Json {
  return typeof raw === "object" && raw !== null && !Array.isArray(raw) ? (raw as Json) : bad();
}

function str(raw: unknown): string {
  return typeof raw === "string" ? raw : bad();
}

function num(raw: unknown): number {
  return typeof raw === "number" && Number.isFinite(raw) ? raw : bad();
}

function strList(raw: unknown): string[] {
  return Array.isArray(raw) ? raw.map(str) : bad();
}

function nullable<T>(check: (raw: unknown) => T): (raw: unknown) => T | null {
  return (raw) => (raw === null ? null : check(raw));
}

/** A key a server may omit (older) reads as null; a present key must be well formed. */
function nullableOrAbsent<T>(check: (raw: unknown) => T): (raw: unknown) => T | null {
  return (raw) => (raw === undefined || raw === null ? null : check(raw));
}

function seqOf(id: string | null): number | null {
  if (id === null || !SEQ_TEXT.test(id)) return null;
  const seq = Number(id);
  return Number.isSafeInteger(seq) ? seq : null;
}

function plannedSteps(raw: unknown): PlannedStep[] {
  if (raw === undefined) return [];
  if (!Array.isArray(raw)) return bad();
  return raw.flatMap((entry) => {
    try {
      const o = obj(entry);
      return [{ step_id: str(o.step_id), text: str(o.text) }];
    } catch {
      return []; // one bad entry drops only itself
    }
  });
}

function cardLine(raw: unknown): StageCardLine {
  const o = obj(raw);
  return { label: str(o.label), value: str(o.value) };
}

/** A tone this page does not know (a newer server's) reads as information: the card is kept, its words intact. */
function cardTone(raw: unknown): CardTone {
  return CARD_TONES.includes(raw as CardTone) ? (raw as CardTone) : "info";
}

function stageCard(raw: unknown): StageCard {
  const o = obj(raw);
  const lines = Array.isArray(o.lines) ? o.lines.map(cardLine) : bad();
  return { stage: str(o.stage), title: str(o.title), tone: cardTone(o.tone), headline: str(o.headline), lines,
    notes: strList(o.notes) };
}

/** A malformed card is dropped (the event stays); a missing one is simply null. */
export function stageCardOrNull(raw: unknown): StageCard | null {
  if (raw === undefined || raw === null) return null;
  try {
    return stageCard(raw);
  } catch {
    return null;
  }
}

type EventData<K extends JobEvent["kind"]> = Extract<JobEvent, { kind: K }>["data"];

const DATA_READERS: { [K in JobEvent["kind"]]: (o: Json) => EventData<K> } = {
  queued: (o) => ({ position: num(o.position) }),
  started: (o) => ({ steps: plannedSteps(o.steps) }),
  step: (o) => ({ step_id: str(o.step_id), index: num(o.index), total: num(o.total), text: str(o.text),
    label: str(o.label), elapsed_s: num(o.elapsed_s), raw: str(o.raw) }),
  log: (o) => ({ text: str(o.text), elapsed_s: nullableOrAbsent(num)(o.elapsed_s) }),
  stage: (o) => ({ run_id: str(o.run_id), name: str(o.name), card: stageCardOrNull(o.card) }),
  done: (o) => {
    const status = str(o.status);
    return { run_id: nullable(str)(o.run_id), status, status_label: o.status_label === undefined ? status : str(o.status_label),
      message: nullable(str)(o.message), elapsed_s: nullableOrAbsent(num)(o.elapsed_s) };
  },
  error: (o) => ({ error: str(o.error), message: str(o.message), elapsed_s: nullableOrAbsent(num)(o.elapsed_s) }),
};

function isJobKind(kind: string): kind is JobEvent["kind"] {
  return Object.hasOwn(DATA_READERS, kind);
}

function isTerminalKind(kind: string): boolean {
  return kind === "done" || kind === "error";
}

function parseJson(text: string): unknown {
  try {
    return JSON.parse(text) as unknown;
  } catch {
    return bad();
  }
}

function readEvent(kind: JobEvent["kind"], seq: number | null, text: string): JobEvent {
  if (seq === null) return bad();
  const data = DATA_READERS[kind](obj(parseJson(text)));
  return { seq, kind, data } as JobEvent;
}

function badTerminal(seq: number | null): TerminalEvent {
  return { seq: seq ?? BAD_TERMINAL_SEQ, kind: "error",
    data: { error: "bad_response", message: BAD_RESPONSE_MESSAGE, elapsed_s: null } };
}

function readClock(text: string): ClockReading {
  return { kind: "clock", elapsed_s: num(obj(parseJson(text)).elapsed_s) };
}

/** For tests: forgets which unknown kinds have warned, so each test sees the first warning. */
export function resetWarnedKinds(): void {
  warnedKinds.clear();
}

function warnUnknownKind(kind: string): void {
  if (warnedKinds.has(kind)) return;
  warnedKinds.add(kind);
  console.warn(`Ignoring an unknown job event kind: ${kind.slice(0, MAX_LOGGED_KIND_CHARS)}`);
}

function item(message: SseMessage, seq: number | null): JobEvent | ClockReading | null {
  const { event: kind, data } = message;
  if (kind === "clock") return readClock(data); // never carries a seq (see `readStreamMessage`)
  if (!isJobKind(kind)) {
    warnUnknownKind(kind);
    return null;
  }
  return readEvent(kind, seq, data);
}

/**
 * Reads one SSE message. `item` is the typed event (or null when it is dropped); `seq` is the message's own id when
 * that is a non-negative integer, set even for a dropped message (Task 6's `watchJob` advances `lastSeq` from it).
 * A bad-id terminal event has `item.seq = MAX_SAFE_INTEGER` and `seq: null`.
 */
export function readStreamMessage(message: SseMessage): StreamRead {
  // A clock block has no seq whatever its id says. A real event with id 2^53-1 would collide with the sentinel
  // `BAD_TERMINAL_SEQ`; the server never gets near it, so that needs no handling.
  const seq = message.event === "clock" ? null : seqOf(message.id);
  try {
    return { item: item(message, seq), seq };
  } catch (error) {
    if (!(error instanceof Malformed)) throw error;
    if (isTerminalKind(message.event)) return { item: badTerminal(seq), seq };
    console.warn(`Dropping a malformed ${message.event} event`);
    return { item: null, seq };
  }
}

export function toStreamItem(message: SseMessage): JobEvent | ClockReading | null {
  return readStreamMessage(message).item;
}

// ---- REST bodies (these throw ApiRequestError like the other guards) -----------------------------------------------

function strictly<T>(read: () => T): T {
  try {
    return read();
  } catch (error) {
    if (!(error instanceof Malformed)) throw error;
    throw new ApiRequestError(0, "bad_response", BAD_RESPONSE_MESSAGE);
  }
}

function activeJob(raw: unknown): ActiveJob | null {
  const o = obj(raw);
  const state = o.state;
  const row = { job_id: str(o.job_id), run_id: nullable(str)(o.run_id), mission_name: str(o.mission_name) };
  return ACTIVE_STATES.includes(state as ActiveJob["state"]) ? { ...row, state: state as ActiveJob["state"] } : null;
}

export function asActiveJobs(raw: unknown): ActiveJob[] {
  return strictly(() => {
    const jobs = obj(raw).jobs;
    if (!Array.isArray(jobs)) return bad();
    return jobs.flatMap((row) => {
      try {
        const job = activeJob(row);
        return job === null ? [] : [job];
      } catch {
        return []; // one bad row drops only itself
      }
    });
  });
}

export function asRunStatus(raw: unknown): RunStatusBody {
  return strictly(() => {
    const o = obj(raw);
    const summary = o.summary === undefined || o.summary === null ? null : obj(o.summary);
    const verdict = summary === null || summary.verdict == null ? null : obj(summary.verdict);
    return { run_id: str(o.run_id), status: str(o.status), status_label: verdict === null ? null : nullableOrAbsent(str)(verdict.label),
      message: nullableOrAbsent(str)(o.message) };
  });
}
