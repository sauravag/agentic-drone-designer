/**
 * Watches one job's event stream with one connection at a time.
 * - Every connection replays from seq 0 (the server ignores Last-Event-ID, so none is sent). Events at or below the
 *   last seq applied are dropped; a seq that skips ahead aborts the connection for a fresh replay instead of a hole.
 * - A failed or dropped connection retries after 1, 2, 4, 8 s, then every 15 s. It gives up after 20 failures in a
 *   row; `reconnectNow()` starts over. Only real progress resets the count: a new event, or a connection that has
 *   stayed healthy (bytes arriving) for a whole silence window. A clock or a heartbeat alone does not.
 * - A connection with no bytes for 45 s (heartbeats count) is dropped and retried.
 * - A 4xx other than 408 and 429 (the server forgot the job: 404) is final.
 * - Once `options.signal` (the mission scope) aborts, no handler runs again and the body is cancelled.
 * - `gave_up` says why: the server could not be reached (or broke off), it did not answer with an event stream, or
 *   its replay kept skipping a seq.
 * - A throw while applying a message or reporting a state (a bug) stops the watcher: it is logged and reported as `gone` with status 0, so the view
 *   ends on a message instead of waiting.
 */
import { errorFromResponse, readJson } from "../api/client";
import { readStreamMessage } from "../api/jobEventGuards";
import type { JobEvent, SseMessage } from "../api/types";
import { readEventStream } from "./sseParser";

export type ConnectionState =
  | { kind: "connecting"; attempt: number }
  | { kind: "live" }
  | { kind: "retrying"; attempt: number; delayMs: number }
  | { kind: "gave_up"; message: string }
  | { kind: "gone"; status: number; message: string }
  | { kind: "closed" };

/** Attempt n waits entry n-1; the last entry repeats. */
export const RECONNECT_DELAYS_MS = [1_000, 2_000, 4_000, 8_000, 15_000] as const;
export const STALL_MS = 45_000;
export const MAX_RECONNECT_ATTEMPTS = 20;

export const CONNECTION_LOST_MESSAGE = "Lost the connection to the server. Reconnecting…";
export const GAVE_UP_MESSAGE =
  "Can't reach the server. The run may still be going on it: press Reconnect, or check that the server is running.";
export const NOT_A_STREAM_MESSAGE = "The server did not answer with a progress stream.";
export const GAP_UNFILLED_MESSAGE = "The server's progress record has a gap that could not be filled.";
/** The `gone` message (status 0) when this page itself failed on an update. */
export const UPDATE_UNREADABLE_MESSAGE = "Lost track of this run: the page could not read an update.";

export interface WatchHandlers {
  onEvent(event: JobEvent): void;
  onClock(elapsedS: number): void;
  onConnection(state: ConnectionState): void;
}

export interface WatchOptions {
  signal: AbortSignal;
  delaysMs?: readonly number[];
  stallMs?: number;
  maxAttempts?: number;
}

export interface JobWatch {
  /** In `retrying` or `gave_up`: resets the attempt count and connects at once. Otherwise does nothing. */
  reconnectNow(): void;
}

/** Why a connection failed; the last cause picks the `gave_up` message. */
type FailureCause = "unreachable" | "not_stream" | "gap";

type ConnectionEnd =
  | { kind: "terminal" }
  | { kind: "retry"; cause: FailureCause }
  | Extract<ConnectionState, { kind: "gone" }>;

interface StallWatch {
  touch(): void;
  stop(): void;
}

/** One connection: its own abort, its stall watch, and its signal (the mission scope or its own abort). */
interface Connection {
  controller: AbortController;
  stall: StallWatch;
  signal: AbortSignal;
}

const TERMINAL: ConnectionEnd = { kind: "terminal" };
const UNREACHABLE: ConnectionEnd = { kind: "retry", cause: "unreachable" };
const NOT_A_STREAM: ConnectionEnd = { kind: "retry", cause: "not_stream" };
const GAP: ConnectionEnd = { kind: "retry", cause: "gap" };
const GAVE_UP_MESSAGES: Record<FailureCause, string> = {
  unreachable: GAVE_UP_MESSAGE,
  not_stream: NOT_A_STREAM_MESSAGE,
  gap: GAP_UNFILLED_MESSAGE,
};
const EVENT_STREAM_TYPE = "text/event-stream";
const HTTP_REQUEST_TIMEOUT = 408;
const HTTP_TOO_MANY_REQUESTS = 429;
const FIRST_CLIENT_ERROR = 400;
const FIRST_SERVER_ERROR = 500;

export function jobEventsPath(jobId: string): string {
  return `/api/jobs/${encodeURIComponent(jobId)}/events`;
}

/** A throw while applying a message (a handler or guard bug), kept apart from a read failure so it stops the watcher. */
class ApplyFailure extends Error {
  constructor(readonly original: unknown) {
    super("watchJob failed to apply a message");
  }
}

function isEventStream(response: Response): boolean {
  const type = response.headers.get("Content-Type") ?? "";
  return type.split(";")[0]!.trim().toLowerCase() === EVENT_STREAM_TYPE;
}

function isFinalStatus(status: number): boolean {
  const isClientError = status >= FIRST_CLIENT_ERROR && status < FIRST_SERVER_ERROR;
  return isClientError && status !== HTTP_REQUEST_TIMEOUT && status !== HTTP_TOO_MANY_REQUESTS;
}

/** Failure n (1-based) waits `delays[n-1]`; past the end, the last delay repeats. */
function delayFor(failures: number, delays: readonly number[]): number {
  return delays[Math.min(failures, delays.length) - 1]!;
}

function cancelBody(response: Response): void {
  void response.body?.cancel().catch(() => undefined);
}

function requestEvents(jobId: string, signal: AbortSignal): Promise<Response> {
  return fetch(jobEventsPath(jobId), {
    method: "GET",
    headers: { Accept: "text/event-stream" },
    credentials: "same-origin",
    cache: "no-store",
    signal,
  });
}

/** What a non-2xx answer means: final (`gone`, with the server's words) or worth another try. */
async function endForFailedAnswer(response: Response): Promise<ConnectionEnd> {
  if (!isFinalStatus(response.status)) {
    cancelBody(response);
    return UNREACHABLE;
  }
  const error = errorFromResponse(response.status, await readJson(response));
  return { kind: "gone", status: response.status, message: error.message };
}

/**
 * Calls `onStall` once no bytes have arrived for `stallMs`. The check compares timestamps, so a timer that fires
 * late (a throttled background tab) never drops a connection that did get bytes in the meantime.
 */
function watchForStall(stallMs: number, onStall: () => void): StallWatch {
  let lastBytesAt = Date.now();
  let timer: ReturnType<typeof setTimeout>;
  const check = (): void => {
    const quietMs = Date.now() - lastBytesAt;
    if (quietMs >= stallMs) onStall();
    else timer = setTimeout(check, stallMs - quietMs);
  };
  timer = setTimeout(check, stallMs);
  return {
    touch: () => {
      lastBytesAt = Date.now();
    },
    stop: () => clearTimeout(timer),
  };
}

export function watchJob(jobId: string, handlers: WatchHandlers, options: WatchOptions): JobWatch {
  const { signal } = options;
  const delays = options.delaysMs ?? RECONNECT_DELAYS_MS;
  const stallMs = options.stallMs ?? STALL_MS;
  const maxAttempts = options.maxAttempts ?? MAX_RECONNECT_ATTEMPTS;
  if (delays.length === 0) throw new RangeError("watchJob needs at least one reconnect delay");

  let lastSeq = -1;
  let failures = 0;
  let stateKind: ConnectionState["kind"] = "connecting";
  let isStopped = false;
  let retryTimer: ReturnType<typeof setTimeout> | undefined;

  const onAbort = (): void => clearTimeout(retryTimer);
  signal.addEventListener("abort", onAbort, { once: true });

  function report(state: ConnectionState): void {
    if (signal.aborted || isStopped) return;
    stateKind = state.kind;
    handlers.onConnection(state);
  }

  function stop(): void {
    isStopped = true;
    clearTimeout(retryTimer);
    signal.removeEventListener("abort", onAbort);
  }

  /** Applies one message, gap-checking its own seq (ruling F2). Returns true when it ends the stream. */
  function applyMessage(message: SseMessage, dropConnection: () => void): boolean {
    const { item, seq } = readStreamMessage(message);
    if (seq !== null) {
      if (seq <= lastSeq) return false; // replayed
      if (seq > lastSeq + 1) {
        dropConnection(); // a hole: start a fresh replay rather than skip it
        return false;
      }
      lastSeq = seq;
      failures = 0;
    }
    if (item === null) return false; // an event this client does not understand; its seq still counts
    if (item.kind === "clock") {
      handlers.onClock(item.elapsed_s);
      return false;
    }
    handlers.onEvent(item);
    return item.kind === "done" || item.kind === "error";
  }

  async function readBody(body: ReadableStream<Uint8Array>, connection: Connection): Promise<ConnectionEnd> {
    report({ kind: "live" });
    let end: ConnectionEnd = UNREACHABLE; // a stream that just stops broke off
    const openedAt = Date.now();
    const onBytes = (): void => {
      connection.stall.touch();
      // A connection healthy for a whole silence window has made progress, even through a long quiet stage.
      if (Date.now() - openedAt >= stallMs) failures = 0;
    };
    const finish = (how: ConnectionEnd): void => {
      end = how;
      connection.controller.abort(); // no further message is delivered, and the body is cancelled
    };
    const onMessage = (message: SseMessage): void => {
      try {
        if (applyMessage(message, () => finish(GAP))) finish(TERMINAL);
      } catch (error) {
        throw new ApplyFailure(error);
      }
    };
    try {
      await readEventStream(body, onMessage, onBytes, connection.signal);
    } catch (error) {
      if (error instanceof ApplyFailure) throw error;
      return UNREACHABLE; // the read failed
    }
    return end;
  }

  async function runConnection(connection: Connection): Promise<ConnectionEnd> {
    let response: Response;
    try {
      response = await requestEvents(jobId, connection.signal);
    } catch {
      return UNREACHABLE; // a network failure, or an abort (the caller checks the mission signal)
    }
    connection.stall.touch();
    if (connection.signal.aborted) {
      cancelBody(response);
      return UNREACHABLE;
    }
    if (!response.ok) return endForFailedAnswer(response);
    if (response.body === null || !isEventStream(response)) {
      cancelBody(response);
      return NOT_A_STREAM;
    }
    return readBody(response.body, connection);
  }

  async function openConnection(): Promise<ConnectionEnd> {
    const controller = new AbortController();
    const stall = watchForStall(stallMs, () => controller.abort());
    const connection: Connection = { controller, stall, signal: AbortSignal.any([signal, controller.signal]) };
    try {
      return await runConnection(connection);
    } finally {
      stall.stop();
      controller.abort(); // nothing of this connection outlives it
    }
  }

  function afterConnection(end: ConnectionEnd): void {
    if (signal.aborted) return;
    if (end.kind === "terminal") {
      report({ kind: "closed" });
      return stop();
    }
    if (end.kind === "gone") {
      report(end);
      return stop();
    }
    failures += 1;
    if (failures >= maxAttempts) return report({ kind: "gave_up", message: GAVE_UP_MESSAGES[end.cause] });
    const delayMs = delayFor(failures, delays);
    // The timer is set before the report, so a reconnectNow() inside onConnection clears it rather than racing it.
    const timer = setTimeout(() => {
      if (retryTimer === timer) connect();
    }, delayMs);
    retryTimer = timer;
    report({ kind: "retrying", attempt: failures, delayMs });
  }

  /** A bug (a handler threw): log it, tell the consumer through the status channel, and stop for good. */
  function failVisibly(error: unknown): void {
    console.error("watchJob stopped on an unexpected error:", error instanceof ApplyFailure ? error.original : error);
    try {
      report({ kind: "gone", status: 0, message: UPDATE_UNREADABLE_MESSAGE });
    } catch (reportError) {
      console.error("watchJob could not report that it stopped:", reportError);
    }
    stop();
  }

  function connect(): void {
    clearTimeout(retryTimer);
    retryTimer = undefined;
    if (signal.aborted || isStopped) return;
    try {
      report({ kind: "connecting", attempt: failures + 1 });
    } catch (error) {
      return failVisibly(error);
    }
    openConnection().then(afterConnection).catch(failVisibly);
  }

  connect();

  return {
    reconnectNow() {
      if (signal.aborted || isStopped || (stateKind !== "retrying" && stateKind !== "gave_up")) return;
      failures = 0;
      connect();
    },
  };
}
