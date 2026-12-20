import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";

import { BAD_RESPONSE_MESSAGE } from "../api/client";
import type { JobEvent } from "../api/types";
import { RAW_JOB_EVENTS, sseBody } from "../test/fixtures";
import { fakeFetch, type FakeRoute } from "../test/fakeFetch";
import { ControlledSse } from "../test/fakeStream";
import {
  CONNECTION_LOST_MESSAGE,
  type ConnectionState,
  GAP_UNFILLED_MESSAGE,
  GAVE_UP_MESSAGE,
  jobEventsPath,
  MAX_RECONNECT_ATTEMPTS,
  NOT_A_STREAM_MESSAGE,
  RECONNECT_DELAYS_MS,
  STALL_MS,
  UPDATE_UNREADABLE_MESSAGE,
  watchJob,
  type WatchHandlers,
} from "./jobStream";

const JOB = "j1";
const ROUTE = `GET ${jobEventsPath(JOB)}`;
const KEEP_ALIVE = ": keep-alive\n\n";
const STOPPED_MESSAGE = "The server stopped before this run finished.";
const NO_SUCH_JOB = "No such job (the server may have restarted since it was started).";

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

/** Lets pending promise chains (fetch, body reads) run without moving the clock. */
async function settle(): Promise<void> {
  await vi.advanceTimersByTimeAsync(0);
}

/** One answer per call, in order; the last one repeats. */
function inOrder(...answers: (() => Response)[]): FakeRoute {
  let call = 0;
  return { response: () => answers[Math.min(call++, answers.length - 1)]!() };
}

function sseResponse(text: string): () => Response {
  return () => new Response(text, { status: 200, headers: { "Content-Type": "text/event-stream" } });
}

function events(...seqs: number[]) {
  return seqs.map((seq) => RAW_JOB_EVENTS[seq]!);
}

function clockBlock(elapsedS: number): string {
  return `event: clock\ndata: ${JSON.stringify({ elapsed_s: elapsedS })}\n\n`;
}

function record() {
  const seen: number[] = [];
  const received: JobEvent[] = [];
  const clocks: number[] = [];
  const states: ConnectionState[] = [];
  const handlers: WatchHandlers = {
    onEvent: (event) => {
      received.push(event);
      seen.push(event.seq);
    },
    onClock: (elapsedS) => clocks.push(elapsedS),
    onConnection: (state) => states.push(state),
  };
  return { seen, received, clocks, states, handlers };
}

function start(handlers: WatchHandlers, overrides: { signal?: AbortSignal } = {}) {
  const controller = new AbortController();
  const watch = watchJob(JOB, handlers, { signal: overrides.signal ?? controller.signal });
  return { controller, watch };
}

const ALL_SEQS = RAW_JOB_EVENTS.map((e) => e.seq);

describe("constants", () => {
  test("hold the values the plan fixes", () => {
    expect(RECONNECT_DELAYS_MS).toEqual([1_000, 2_000, 4_000, 8_000, 15_000]);
    expect([STALL_MS, MAX_RECONNECT_ATTEMPTS]).toEqual([45_000, 20]);
    expect(CONNECTION_LOST_MESSAGE).toBe("Lost the connection to the server. Reconnecting…");
    expect(GAVE_UP_MESSAGE).toBe(
      "Can't reach the server. The run may still be going on it: press Reconnect, or check that the server is running.",
    );
  });

  test("jobEventsPath encodes the job id", () => {
    expect(jobEventsPath("a/b c")).toBe("/api/jobs/a%2Fb%20c/events");
  });
});

describe("watchJob", () => {
  test("replays, follows live, and stops after done", async () => {
    const sse = new ControlledSse();
    const { calls } = fakeFetch({ [ROUTE]: { response: () => sse.response() } });
    const { seen, states, handlers } = record();
    start(handlers);
    await settle();
    sse.push(sseBody(RAW_JOB_EVENTS.slice(0, 10)));
    await settle();
    expect(seen).toEqual(ALL_SEQS.slice(0, 10));
    sse.push(sseBody(RAW_JOB_EVENTS.slice(10)));
    await settle();
    expect(seen).toEqual(ALL_SEQS);
    expect(states).toEqual([{ kind: "connecting", attempt: 1 }, { kind: "live" }, { kind: "closed" }]);
    expect(sse.cancelled).toBe(true);
    await vi.advanceTimersByTimeAsync(60_000);
    expect(calls).toHaveLength(1);
  });

  test("asks for an event stream, same-origin and uncached, without Last-Event-ID", async () => {
    const { calls } = fakeFetch({ [ROUTE]: { status: 200, sse: sseBody(RAW_JOB_EVENTS) } });
    start(record().handlers);
    await settle();
    const init = calls[0]!.init;
    expect([calls[0]!.method, calls[0]!.path]).toEqual(["GET", "/api/jobs/j1/events"]);
    expect(init.headers).toEqual({ Accept: "text/event-stream" });
    expect([init.credentials, init.cache]).toEqual(["same-origin", "no-store"]);
    expect(init.signal).toBeInstanceOf(AbortSignal);
  });

  test("a dropped stream reconnects and skips the events it already has", async () => {
    const first = new ControlledSse();
    const { calls } = fakeFetch({ [ROUTE]: inOrder(() => first.response(), sseResponse(sseBody(RAW_JOB_EVENTS))) });
    const { seen, states, handlers } = record();
    start(handlers);
    await settle();
    first.push(sseBody(events(0, 1, 2, 3, 4)));
    first.close();
    await settle();
    expect(states.at(-1)).toEqual({ kind: "retrying", attempt: 1, delayMs: 1_000 });
    await vi.advanceTimersByTimeAsync(1_000);
    expect(calls).toHaveLength(2);
    expect(seen).toEqual(ALL_SEQS); // each once, in order
    expect(states).toContainEqual({ kind: "retrying", attempt: 1, delayMs: 1_000 });
    expect(states.at(-1)).toEqual({ kind: "closed" });
  });

  test("a network failure retries with backoff 1 s, 2 s, 4 s", async () => {
    const { calls } = fakeFetch({});
    const { states, handlers } = record();
    start(handlers);
    await settle();
    for (const [index, delayMs] of [1_000, 2_000, 4_000].entries()) {
      expect(calls).toHaveLength(index + 1);
      await vi.advanceTimersByTimeAsync(delayMs - 1);
      expect(calls).toHaveLength(index + 1);
      await vi.advanceTimersByTimeAsync(1);
    }
    expect(calls).toHaveLength(4);
    const delays = states.flatMap((s) => (s.kind === "retrying" ? [s.delayMs] : []));
    expect(delays).toEqual([1_000, 2_000, 4_000, 8_000]); // the 4th failure now waits 8 s
    expect(states).toContainEqual({ kind: "connecting", attempt: 4 });
  });

  test("after 8 s the delay stays at 15 s", async () => {
    const { calls } = fakeFetch({});
    const { states, handlers } = record();
    start(handlers);
    await vi.advanceTimersByTimeAsync(1_000 + 2_000 + 4_000 + 8_000 + 15_000 + 15_000);
    expect(calls).toHaveLength(7);
    const delays = states.flatMap((s) => (s.kind === "retrying" ? [s.delayMs] : []));
    expect(delays).toEqual([1_000, 2_000, 4_000, 8_000, 15_000, 15_000, 15_000]);
  });

  test("a 404 is final with the server's message", async () => {
    const { calls } = fakeFetch({ [ROUTE]: { status: 404, json: { error: "not_found", message: NO_SUCH_JOB } } });
    const { states, handlers } = record();
    start(handlers);
    await settle();
    expect(states.at(-1)).toEqual({ kind: "gone", status: 404, message: NO_SUCH_JOB });
    await vi.advanceTimersByTimeAsync(60_000);
    expect(calls).toHaveLength(1);
  });

  test.each([400, 403, 410])("a %i without the envelope is final and says what the server answered", async (status) => {
    const { calls } = fakeFetch({ [ROUTE]: { status, text: "<html>nope</html>" } });
    const { states, handlers } = record();
    start(handlers);
    await settle();
    expect(states.at(-1)).toEqual({ kind: "gone", status, message: `The server answered ${status}.` });
    await vi.advanceTimersByTimeAsync(60_000);
    expect(calls).toHaveLength(1);
  });

  test.each([408, 429, 500, 503])("a %i is retried", async (status) => {
    const { calls } = fakeFetch({
      [ROUTE]: inOrder(() => new Response("busy", { status }), sseResponse(sseBody(RAW_JOB_EVENTS))),
    });
    const { states, handlers } = record();
    start(handlers);
    await settle();
    expect(states.at(-1)).toEqual({ kind: "retrying", attempt: 1, delayMs: 1_000 });
    await vi.advanceTimersByTimeAsync(1_000);
    expect(calls).toHaveLength(2);
    expect(states.at(-1)).toEqual({ kind: "closed" });
  });

  test("a read failure mid-stream is retried", async () => {
    const first = new ControlledSse();
    fakeFetch({ [ROUTE]: inOrder(() => first.response(), sseResponse(sseBody(RAW_JOB_EVENTS))) });
    const { seen, states, handlers } = record();
    start(handlers);
    await settle();
    first.push(sseBody(events(0, 1)));
    first.fail();
    await settle();
    expect(states.at(-1)).toEqual({ kind: "retrying", attempt: 1, delayMs: 1_000 });
    await vi.advanceTimersByTimeAsync(1_000);
    expect(seen).toEqual(ALL_SEQS);
  });

  test("a silent connection is dropped after 45 s and reopened", async () => {
    const first = new ControlledSse();
    const { calls } = fakeFetch({ [ROUTE]: inOrder(() => first.response(), sseResponse(sseBody(RAW_JOB_EVENTS))) });
    const { states, handlers } = record();
    start(handlers);
    await settle();
    first.push(sseBody(events(0, 1)));
    await vi.advanceTimersByTimeAsync(44_000);
    expect(first.cancelled).toBe(false);
    expect(states.at(-1)).toEqual({ kind: "live" });
    await vi.advanceTimersByTimeAsync(1_000);
    expect(first.cancelled).toBe(true);
    expect(states.at(-1)).toEqual({ kind: "retrying", attempt: 1, delayMs: 1_000 });
    expect(calls).toHaveLength(1);
    await vi.advanceTimersByTimeAsync(1_000);
    expect(calls).toHaveLength(2);
  });

  test("the stall clock counts from the last bytes, not from when its timer was set", async () => {
    const first = new ControlledSse();
    fakeFetch({ [ROUTE]: inOrder(() => first.response(), sseResponse(sseBody(RAW_JOB_EVENTS))) });
    start(record().handlers);
    await settle();
    await vi.advanceTimersByTimeAsync(30_000);
    first.push(sseBody(events(0)));
    await vi.advanceTimersByTimeAsync(15_000 + 29_999); // the first timer fires at 45 s and finds only 15 s of quiet
    expect(first.cancelled).toBe(false);
    await vi.advanceTimersByTimeAsync(1);
    expect(first.cancelled).toBe(true);
  });

  test("a request that never answers is dropped after 45 s", async () => {
    const hang = vi.fn(
      (_path: string, init: RequestInit) =>
        new Promise<Response>((_resolve, reject) => {
          init.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
        }),
    );
    vi.stubGlobal("fetch", hang);
    const { states, handlers } = record();
    start(handlers);
    await vi.advanceTimersByTimeAsync(STALL_MS);
    expect(states.at(-1)).toEqual({ kind: "retrying", attempt: 1, delayMs: 1_000 });
    await vi.advanceTimersByTimeAsync(1_000);
    expect(hang).toHaveBeenCalledTimes(2);
  });

  test("heartbeats keep a quiet connection alive", async () => {
    const sse = new ControlledSse();
    const { calls } = fakeFetch({ [ROUTE]: { response: () => sse.response() } });
    const { states, handlers } = record();
    start(handlers);
    await settle();
    sse.push(sseBody(events(0, 1)));
    for (let second = 15; second <= 180; second += 15) {
      await vi.advanceTimersByTimeAsync(15_000);
      sse.push(KEEP_ALIVE);
    }
    await settle();
    expect(calls).toHaveLength(1);
    expect(sse.cancelled).toBe(false);
    expect(states.at(-1)).toEqual({ kind: "live" });
  });

  test("an event that skips a seq forces a fresh replay", async () => {
    const { calls } = fakeFetch({
      [ROUTE]: inOrder(sseResponse(sseBody(events(0, 1, 3))), sseResponse(sseBody(events(0, 1, 2, 3)))),
    });
    const { seen, states, handlers } = record();
    start(handlers);
    await settle();
    expect(seen).toEqual([0, 1]);
    expect(states.at(-1)).toEqual({ kind: "retrying", attempt: 1, delayMs: 1_000 });
    await vi.advanceTimersByTimeAsync(1_000);
    expect(calls).toHaveLength(2);
    expect(seen).toEqual([0, 1, 2, 3]);
  });

  test("an unknown kind with a valid id is skipped without a reconnect", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    const novel = { seq: 2, kind: "novel_kind", data: {} };
    const done = { seq: 3, kind: "done", data: RAW_JOB_EVENTS.at(-1)!.data };
    const { calls } = fakeFetch({ [ROUTE]: { status: 200, sse: sseBody([...events(0, 1), novel, done]) } });
    const { seen, states, handlers } = record();
    start(handlers);
    await vi.advanceTimersByTimeAsync(60_000);
    expect(calls).toHaveLength(1);
    expect(seen).toEqual([0, 1, 3]);
    expect(states.at(-1)).toEqual({ kind: "closed" });
  });

  test("a terminal event with an unreadable id ends the stream", async () => {
    const { calls } = fakeFetch({
      [ROUTE]: { status: 200, sse: `${sseBody(events(0, 1))}id: x\nevent: done\ndata: {}\n\n${sseBody(events(2))}` },
    });
    const { received, states, handlers } = record();
    start(handlers);
    await vi.advanceTimersByTimeAsync(60_000);
    expect(calls).toHaveLength(1);
    expect(received.map((e) => e.kind)).toEqual(["queued", "started", "error"]);
    expect(received.at(-1)!.data).toMatchObject({ error: "bad_response", message: BAD_RESPONSE_MESSAGE });
    expect(states.at(-1)).toEqual({ kind: "closed" });
  });

  test("aborting the mission signal closes the stream and never retries", async () => {
    const sse = new ControlledSse();
    const { calls } = fakeFetch({ [ROUTE]: { response: () => sse.response() } });
    const { seen, clocks, states, handlers } = record();
    const { controller } = start(handlers);
    await settle();
    sse.push(sseBody(events(0, 1)));
    await settle();
    const statesBefore = states.length;
    controller.abort();
    await settle();
    expect(sse.cancelled).toBe(true);
    sse.push(sseBody(events(2)) + clockBlock(3));
    await vi.advanceTimersByTimeAsync(60_000);
    expect(seen).toEqual([0, 1]);
    expect(clocks).toEqual([]);
    expect(states).toHaveLength(statesBefore);
    expect(calls).toHaveLength(1);
  });

  test("aborting while it waits to retry cancels the retry", async () => {
    const { calls } = fakeFetch({});
    const { states, handlers } = record();
    const { controller } = start(handlers);
    await settle();
    expect(states.at(-1)?.kind).toBe("retrying");
    controller.abort();
    await vi.advanceTimersByTimeAsync(60_000);
    expect(calls).toHaveLength(1);
    expect(states.at(-1)?.kind).toBe("retrying");
  });

  test("an abort during the request calls no handler", async () => {
    let release: (response: Response) => void = () => undefined;
    vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>((resolve) => (release = resolve))));
    const { states, handlers } = record();
    const { controller } = start(handlers);
    controller.abort();
    release(new Response(sseBody(RAW_JOB_EVENTS), { status: 200 }));
    await vi.advanceTimersByTimeAsync(60_000);
    expect(states).toEqual([{ kind: "connecting", attempt: 1 }]);
  });

  test("an abort while reading a 404 body calls no handler", async () => {
    const controller = new AbortController();
    fakeFetch({
      [ROUTE]: () => {
        controller.abort();
        return { status: 404, json: { error: "not_found", message: NO_SUCH_JOB } };
      },
    });
    const { states, handlers } = record();
    watchJob(JOB, handlers, { signal: controller.signal });
    await vi.advanceTimersByTimeAsync(60_000);
    expect(states).toEqual([{ kind: "connecting", attempt: 1 }]);
  });

  test("an already-aborted signal never connects", async () => {
    const { calls } = fakeFetch({});
    const { states, handlers } = record();
    const controller = new AbortController();
    controller.abort();
    start(handlers, { signal: controller.signal });
    await vi.advanceTimersByTimeAsync(60_000);
    expect([calls.length, states.length]).toEqual([0, 0]);
  });

  test("gives up after 20 failed attempts and reconnectNow starts over", async () => {
    const { calls } = fakeFetch({});
    const { states, handlers } = record();
    const { watch } = start(handlers);
    await vi.advanceTimersByTimeAsync(10 * 60_000);
    expect(calls).toHaveLength(MAX_RECONNECT_ATTEMPTS);
    expect(states.at(-1)).toEqual({ kind: "gave_up", message: GAVE_UP_MESSAGE });
    expect(states.filter((s) => s.kind === "retrying")).toHaveLength(MAX_RECONNECT_ATTEMPTS - 1);
    watch.reconnectNow();
    expect(states.at(-1)).toEqual({ kind: "connecting", attempt: 1 });
    expect(calls).toHaveLength(MAX_RECONNECT_ATTEMPTS + 1);
    await settle();
    expect(states.at(-1)).toEqual({ kind: "retrying", attempt: 1, delayMs: 1_000 });
  });

  test("reconnectNow while retrying connects at once with the count reset", async () => {
    const { calls } = fakeFetch({});
    const { states, handlers } = record();
    const { watch } = start(handlers);
    await vi.advanceTimersByTimeAsync(1_000);
    expect(states.at(-1)).toEqual({ kind: "retrying", attempt: 2, delayMs: 2_000 });
    watch.reconnectNow();
    expect(calls).toHaveLength(3);
    expect(states.at(-1)).toEqual({ kind: "connecting", attempt: 1 });
    await vi.advanceTimersByTimeAsync(2_000); // the cancelled 2 s retry never fires
    expect(calls).toHaveLength(4); // only the new 1 s retry did
  });

  test("reconnectNow does nothing while live, closed or after an abort", async () => {
    const sse = new ControlledSse();
    const { calls } = fakeFetch({ [ROUTE]: { response: () => sse.response() } });
    const { states, handlers } = record();
    const { watch, controller } = start(handlers);
    await settle();
    watch.reconnectNow();
    expect(calls).toHaveLength(1);
    sse.push(sseBody(RAW_JOB_EVENTS));
    await settle();
    expect(states.at(-1)).toEqual({ kind: "closed" });
    watch.reconnectNow();
    controller.abort();
    watch.reconnectNow();
    await vi.advanceTimersByTimeAsync(60_000);
    expect(calls).toHaveLength(1);
  });

  test("the server's stopped error ends the stream", async () => {
    const stopped = { seq: 4, kind: "error", data: { error: "internal", message: STOPPED_MESSAGE } };
    const { calls } = fakeFetch({ [ROUTE]: { status: 200, sse: sseBody([...events(0, 1, 2, 3), stopped]) } });
    const { received, states, handlers } = record();
    start(handlers);
    await vi.advanceTimersByTimeAsync(60_000);
    expect(received.at(-1)).toEqual({
      seq: 4,
      kind: "error",
      data: { error: "internal", message: STOPPED_MESSAGE, elapsed_s: null },
    });
    expect(states.at(-1)).toEqual({ kind: "closed" });
    expect(calls).toHaveLength(1);
  });

  test("clock readings reach onClock but do not reset the attempt count", async () => {
    fakeFetch({ [ROUTE]: inOrder(sseResponse(""), sseResponse(""), sseResponse(clockBlock(12.5)), sseResponse("")) });
    const { clocks, states, handlers } = record();
    start(handlers);
    await settle();
    expect(states.at(-1)).toEqual({ kind: "retrying", attempt: 1, delayMs: 1_000 });
    await vi.advanceTimersByTimeAsync(1_000);
    expect(states.at(-1)).toEqual({ kind: "retrying", attempt: 2, delayMs: 2_000 });
    await vi.advanceTimersByTimeAsync(2_000);
    expect(clocks).toEqual([12.5]);
    expect(states.at(-1)).toEqual({ kind: "retrying", attempt: 3, delayMs: 4_000 });
  });

  test("a stream that drops right after each clock still gives up after 20", async () => {
    const { calls } = fakeFetch({ [ROUTE]: { status: 200, sse: sseBody(events(0)) + clockBlock(1) } });
    const { states, handlers } = record();
    start(handlers);
    await vi.advanceTimersByTimeAsync(10 * 60_000);
    expect(calls).toHaveLength(MAX_RECONNECT_ATTEMPTS);
    expect(states.at(-1)).toEqual({ kind: "gave_up", message: GAVE_UP_MESSAGE });
  });

  test("drops after a short healthy spell (under 45 s of clocks) still count", async () => {
    const streams: ControlledSse[] = [];
    const { calls } = fakeFetch({ [ROUTE]: { response: () => streams[streams.push(new ControlledSse()) - 1]!.response() } });
    const { states, handlers } = record();
    start(handlers);
    for (let connection = 0; connection < MAX_RECONNECT_ATTEMPTS; connection += 1) {
      await settle();
      const sse = streams.at(-1)!;
      for (let second = 0; second <= 30; second += 15) {
        sse.push(clockBlock(second));
        await vi.advanceTimersByTimeAsync(15_000);
      }
      sse.close();
      await settle();
      const last = states.at(-1)!;
      if (last.kind === "retrying") await vi.advanceTimersByTimeAsync(last.delayMs);
    }
    expect(calls).toHaveLength(MAX_RECONNECT_ATTEMPTS);
    expect(states.at(-1)).toEqual({ kind: "gave_up", message: GAVE_UP_MESSAGE });
  });

  test("a long quiet stage with drops after more than 45 s of healthy clocks never gives up", async () => {
    const streams: ControlledSse[] = [];
    const { calls } = fakeFetch({ [ROUTE]: { response: () => streams[streams.push(new ControlledSse()) - 1]!.response() } });
    const { states, handlers } = record();
    start(handlers);
    const connections = MAX_RECONNECT_ATTEMPTS + 5;
    for (let connection = 0; connection < connections; connection += 1) {
      await settle();
      const sse = streams.at(-1)!;
      for (let second = 0; second <= 45; second += 15) {
        sse.push(clockBlock(second));
        await vi.advanceTimersByTimeAsync(second < 45 ? 15_000 : 0);
      }
      sse.close();
      await settle();
      expect(states.at(-1)).toEqual({ kind: "retrying", attempt: 1, delayMs: 1_000 });
      await vi.advanceTimersByTimeAsync(1_000);
    }
    expect(calls).toHaveLength(connections + 1);
    expect(states.some((s) => s.kind === "gave_up")).toBe(false);
  });

  test("a new event resets the attempt count but a replayed one does not", async () => {
    fakeFetch({
      [ROUTE]: inOrder(
        sseResponse(sseBody(events(0))),
        sseResponse(sseBody(events(0))),
        sseResponse(sseBody(events(0, 1))),
      ),
    });
    const { states, handlers } = record();
    start(handlers);
    await settle();
    expect(states.at(-1)).toEqual({ kind: "retrying", attempt: 1, delayMs: 1_000 });
    await vi.advanceTimersByTimeAsync(1_000);
    expect(states.at(-1)).toEqual({ kind: "retrying", attempt: 2, delayMs: 2_000 });
    await vi.advanceTimersByTimeAsync(2_000);
    expect(states.at(-1)).toEqual({ kind: "retrying", attempt: 1, delayMs: 1_000 });
  });

  test("a handler that throws stops the watcher and tells the consumer, not retried", async () => {
    const error = vi.spyOn(console, "error").mockImplementation(() => undefined);
    const { calls } = fakeFetch({ [ROUTE]: { status: 200, sse: sseBody(RAW_JOB_EVENTS) } });
    const { states, handlers } = record();
    start({ ...handlers, onEvent: () => { throw new Error("bug"); } });
    await vi.advanceTimersByTimeAsync(60_000);
    expect(calls).toHaveLength(1);
    expect(states.at(-1)).toEqual({ kind: "gone", status: 0, message: UPDATE_UNREADABLE_MESSAGE });
    expect(UPDATE_UNREADABLE_MESSAGE).toBe("Lost track of this run: the page could not read an update.");
    expect(error).toHaveBeenCalledWith(expect.stringContaining("watchJob"), expect.any(Error));
  });

  test("an onConnection that throws on the failure report is still logged, never thrown", async () => {
    const error = vi.spyOn(console, "error").mockImplementation(() => undefined);
    fakeFetch({ [ROUTE]: { status: 200, sse: sseBody(RAW_JOB_EVENTS) } });
    const onConnection = vi.fn((state: ConnectionState) => {
      if (state.kind === "live" || state.kind === "gone") throw new Error("bug");
    });
    start({ ...record().handlers, onConnection });
    await vi.advanceTimersByTimeAsync(60_000);
    expect(onConnection).toHaveBeenLastCalledWith({ kind: "gone", status: 0, message: UPDATE_UNREADABLE_MESSAGE });
    expect(error).toHaveBeenCalledTimes(2);
  });

  test("reconnectNow inside the retrying callback opens exactly one connection", async () => {
    const { calls } = fakeFetch({});
    const { states, handlers } = record();
    let isFirstRetry = true;
    const watch = watchJob(JOB, {
      ...handlers,
      onConnection: (state) => {
        handlers.onConnection(state);
        if (state.kind === "retrying" && isFirstRetry) {
          isFirstRetry = false;
          watch.reconnectNow();
        }
      },
    }, { signal: new AbortController().signal });
    await settle();
    expect(calls).toHaveLength(2); // the first try, and the reconnect at once
    await vi.advanceTimersByTimeAsync(1_000);
    expect(calls).toHaveLength(3); // only the 2nd connection's own 1 s retry, not a leftover timer as well
    await vi.advanceTimersByTimeAsync(2_000);
    expect(calls).toHaveLength(4);
    expect(states.filter((s) => s.kind === "connecting")).toHaveLength(4);
  });

  test("a 2xx that is not an event stream is never live, retries, and gives up saying so", async () => {
    const { calls } = fakeFetch({ [ROUTE]: { status: 200, json: { not: "a stream" } } });
    const { states, handlers } = record();
    start(handlers);
    await settle();
    expect(states.at(-1)).toEqual({ kind: "retrying", attempt: 1, delayMs: 1_000 });
    await vi.advanceTimersByTimeAsync(10 * 60_000);
    expect(states.some((s) => s.kind === "live")).toBe(false);
    expect(calls).toHaveLength(MAX_RECONNECT_ATTEMPTS);
    expect(states.at(-1)).toEqual({ kind: "gave_up", message: NOT_A_STREAM_MESSAGE });
    expect(NOT_A_STREAM_MESSAGE).toBe("The server did not answer with a progress stream.");
  });

  test("an event-stream content type with parameters counts as a stream", async () => {
    fakeFetch({
      [ROUTE]: { response: () => new Response(sseBody(RAW_JOB_EVENTS), { headers: { "Content-Type": "Text/Event-Stream; charset=utf-8" } }) },
    });
    const { states, handlers } = record();
    start(handlers);
    await settle();
    expect(states.at(-1)).toEqual({ kind: "closed" });
  });

  test("giving up after repeated seq gaps says the record has a gap", async () => {
    const { calls } = fakeFetch({ [ROUTE]: { status: 200, sse: sseBody(events(0, 1, 3)) } });
    const { states, handlers } = record();
    start(handlers);
    await vi.advanceTimersByTimeAsync(10 * 60_000);
    expect(calls).toHaveLength(MAX_RECONNECT_ATTEMPTS);
    expect(states.at(-1)).toEqual({ kind: "gave_up", message: GAP_UNFILLED_MESSAGE });
    expect(GAP_UNFILLED_MESSAGE).toBe("The server's progress record has a gap that could not be filled.");
  });

  test("the gave_up message follows the LAST failure's cause, whatever came before", async () => {
    const gap = (): Response =>
      new Response(sseBody(events(0, 1, 3)), { status: 200, headers: { "Content-Type": "text/event-stream" } });
    const down = (): Response => new Response("", { status: 503 });
    const FIRST_RUN_OF_GAPS = 10;
    const toGap = (end: () => Response): FakeRoute =>
      inOrder(...Array.from({ length: FIRST_RUN_OF_GAPS }, () => gap), end);

    fakeFetch({ [ROUTE]: toGap(down) });
    const gapThenDown = record();
    start(gapThenDown.handlers);
    await vi.advanceTimersByTimeAsync(10 * 60_000);
    expect(gapThenDown.states.at(-1)).toEqual({ kind: "gave_up", message: GAVE_UP_MESSAGE });

    vi.unstubAllGlobals();
    fakeFetch({ [ROUTE]: inOrder(...Array.from({ length: FIRST_RUN_OF_GAPS }, () => down), gap) });
    const downThenGap = record();
    start(downThenGap.handlers);
    await vi.advanceTimersByTimeAsync(10 * 60_000);
    expect(downThenGap.states.at(-1)).toEqual({ kind: "gave_up", message: GAP_UNFILLED_MESSAGE });
  });

  test("a guard that throws while applying a message ends on the visible gone state", async () => {
    const error = vi.spyOn(console, "error").mockImplementation(() => undefined);
    vi.spyOn(console, "warn").mockImplementation(() => {
      throw new Error("guard bug");
    });
    const novel = { seq: 2, kind: "never_seen_kind", data: {} };
    const { calls } = fakeFetch({ [ROUTE]: { status: 200, sse: sseBody([...events(0, 1), novel]) } });
    const { states, handlers } = record();
    start(handlers);
    await vi.advanceTimersByTimeAsync(60_000);
    expect(calls).toHaveLength(1);
    expect(states.at(-1)).toEqual({ kind: "gone", status: 0, message: UPDATE_UNREADABLE_MESSAGE });
    expect(error).toHaveBeenCalledWith(expect.stringContaining("watchJob"), expect.any(Error));
  });

  test("an onConnection that throws on connecting ends on gone and never fetches", async () => {
    const error = vi.spyOn(console, "error").mockImplementation(() => undefined);
    const { calls } = fakeFetch({ [ROUTE]: { status: 200, sse: sseBody(RAW_JOB_EVENTS) } });
    const onConnection = vi.fn((state: ConnectionState) => {
      if (state.kind === "connecting") throw new Error("bug");
    });
    expect(() => start({ ...record().handlers, onConnection })).not.toThrow();
    await vi.advanceTimersByTimeAsync(60_000);
    expect(calls).toHaveLength(0);
    expect(onConnection).toHaveBeenLastCalledWith({ kind: "gone", status: 0, message: UPDATE_UNREADABLE_MESSAGE });
    expect(error).toHaveBeenCalledWith(expect.stringContaining("watchJob"), expect.any(Error));
  });

  test("an event after the terminal one in the same chunk is not delivered", async () => {
    const late = { seq: RAW_JOB_EVENTS.length, kind: "log", data: { text: "late", elapsed_s: 1 } };
    const { calls } = fakeFetch({ [ROUTE]: { status: 200, sse: sseBody([...RAW_JOB_EVENTS, late]) + clockBlock(9) } });
    const { seen, clocks, states, handlers } = record();
    start(handlers);
    await vi.advanceTimersByTimeAsync(60_000);
    expect(seen).toEqual(ALL_SEQS);
    expect(clocks).toEqual([]);
    expect(states.at(-1)).toEqual({ kind: "closed" });
    expect(calls).toHaveLength(1);
  });

  test("rejects an empty delay list", () => {
    expect(() => watchJob(JOB, record().handlers, { signal: new AbortController().signal, delaysMs: [] })).toThrow(
      RangeError,
    );
  });
});
