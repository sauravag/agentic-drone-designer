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
 * - A handler that throws (a bug) stops the watcher: it is logged and reported as `gone` with status 0, so the view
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
  | { kind: "gave_up" }
  | { kind: "gone"; status: number; message: string }
  | { kind: "closed" };

/** Attempt n waits entry n-1; the last entry repeats. */
export const RECONNECT_DELAYS_MS = [1_000, 2_000, 4_000, 8_000, 15_000] as const;
export const STALL_MS = 45_000;
export const MAX_RECONNECT_ATTEMPTS = 20;

export const CONNECTION_LOST_MESSAGE = "Lost the connection to the server. Reconnecting…";
export const GAVE_UP_MESSAGE =
  "Can't reach the server. The run may still be going on it: press Reconnect, or check that the server is running.";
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

type ConnectionEnd = { kind: "terminal" } | { kind: "retry" } | Extract<ConnectionState, { kind: "gone" }>;

interface StallWatch {
  touch(): void;
  stop(): void;
}

const TERMINAL: ConnectionEnd = { kind: "terminal" };
const RETRY: ConnectionEnd = { kind: "retry" };
const HTTP_REQUEST_TIMEOUT = 408;
const HTTP_TOO_MANY_REQUESTS = 429;
const FIRST_CLIENT_ERROR = 400;
const FIRST_SERVER_ERROR = 500;

export function jobEventsPath(jobId: string): string {
  return `/api/jobs/${encodeURIComponent(jobId)}/events`;
}

/** A handler's own exception, kept apart from a read failure so a bug stops the watcher instead of looping. */
class HandlerFailure extends Error {
  constructor(readonly original: unknown) {
    super("A watchJob handler threw");
  }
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
    return RETRY;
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

  function callHandler(call: () => void): void {
    try {
      call();
    } catch (error) {
      throw new HandlerFailure(error);
    }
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
      callHandler(() => handlers.onClock(item.elapsed_s));
      return false;
    }
    callHandler(() => handlers.onEvent(item));
    return item.kind === "done" || item.kind === "error";
  }

  async function readBody(response: Response, connection: AbortController, stall: StallWatch): Promise<ConnectionEnd> {
    if (response.body === null) return RETRY;
    report({ kind: "live" });
    let sawTerminal = false;
    const openedAt = Date.now();
    const onBytes = (): void => {
      stall.touch();
      // A connection healthy for a whole silence window has made progress, even through a long quiet stage.
      if (Date.now() - openedAt >= stallMs) failures = 0;
    };
    const drop = (): void => connection.abort();
    const onMessage = (message: SseMessage): void => {
      if (applyMessage(message, drop)) {
        sawTerminal = true;
        drop(); // cancels the body
      }
    };
    try {
      await readEventStream(response.body, onMessage, onBytes, AbortSignal.any([signal, connection.signal]));
    } catch (error) {
      if (error instanceof HandlerFailure) throw error;
      return RETRY; // the read failed
    }
    return sawTerminal ? TERMINAL : RETRY;
  }

  async function runConnection(connection: AbortController, stall: StallWatch): Promise<ConnectionEnd> {
    let response: Response;
    try {
      response = await requestEvents(jobId, AbortSignal.any([signal, connection.signal]));
    } catch {
      return RETRY; // a network failure, or an abort (the caller checks the mission signal)
    }
    stall.touch();
    if (signal.aborted || connection.signal.aborted) {
      cancelBody(response);
      return RETRY;
    }
    return response.ok ? readBody(response, connection, stall) : endForFailedAnswer(response);
  }

  async function openConnection(): Promise<ConnectionEnd> {
    const connection = new AbortController();
    const stall = watchForStall(stallMs, () => connection.abort());
    try {
      return await runConnection(connection, stall);
    } finally {
      stall.stop();
      connection.abort(); // nothing of this connection outlives it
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
    if (failures >= maxAttempts) return report({ kind: "gave_up" });
    const delayMs = delayFor(failures, delays);
    report({ kind: "retrying", attempt: failures, delayMs });
    retryTimer = setTimeout(connect, delayMs);
  }

  /** A bug (a handler threw): log it, tell the consumer through the status channel, and stop for good. */
  function failVisibly(error: unknown): void {
    console.error("watchJob stopped on an unexpected error:", error instanceof HandlerFailure ? error.original : error);
    try {
      report({ kind: "gone", status: 0, message: UPDATE_UNREADABLE_MESSAGE });
    } catch (reportError) {
      console.error("watchJob could not report that it stopped:", reportError);
    }
    stop();
  }

  function connect(): void {
    if (signal.aborted || isStopped) return;
    report({ kind: "connecting", attempt: failures + 1 });
    openConnection().then(afterConnection).catch(failVisibly);
  }

  connect();

  return {
    reconnectNow() {
      if (signal.aborted || isStopped || (stateKind !== "retrying" && stateKind !== "gave_up")) return;
      clearTimeout(retryTimer);
      failures = 0;
      connect();
    },
  };
}
