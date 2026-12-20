import { describe, expect, test } from "vitest";

import type { JobEvent } from "../api/types";
import { JOB_EVENTS } from "../test/fixtures";
import { endedHeading } from "../run/runOutcome";
import { initProgress, MAX_LOG_LINES, progressReducer, SERVER_LOG_EVENTS_MAX, type ProgressState } from "./progressState";

const RUN = "20261219T101500Z-g1-demo";

function apply(state: ProgressState, events: readonly JobEvent[]): ProgressState {
  return events.reduce((s, event) => progressReducer(s, { type: "event", event, at: event.seq }), state);
}
const run = (events: readonly JobEvent[] = JOB_EVENTS): ProgressState => apply(initProgress("j1"), events);

function deepFreeze<T>(value: T): T {
  if (typeof value === "object" && value !== null && !Object.isFrozen(value)) {
    Object.freeze(value);
    Object.values(value).forEach(deepFreeze);
  }
  return value;
}

function logEvent(seq: number): JobEvent {
  return { seq, kind: "log", data: { text: `line ${seq}`, elapsed_s: null } };
}

describe("initProgress", () => {
  test("starts waiting, connecting and before the first seq", () => {
    expect(initProgress("j9")).toEqual({
      jobId: "j9", phase: "waiting", steps: [], current: null, cards: [], log: [], logDropped: 0, runId: null,
      elapsed: null, connection: { kind: "connecting", attempt: 1 }, lastSeq: -1, outcome: null,
    });
  });
});

describe("progressReducer over the fixture", () => {
  test("ends finished with every card in order", () => {
    const state = run();
    expect(state.phase).toBe("ended");
    expect(state.outcome).toEqual({
      kind: "finished", jobId: "j1", runId: RUN, status: "converged", statusLabel: "Works", message: null, elapsedS: 754.2,
    });
    expect(state.cards.map((c) => c.title)).toEqual(
      expect.arrayContaining(["Design check 1", "Design check 2", "Simulated flight test"]),
    );
    expect(state.cards.find((c) => c.title === "Design check 1")!.tone).toBe("fail");
    expect(state.cards.find((c) => c.title === "Design check 1")!.headline).toBe("1 of 5 checks failed: Endurance");
    expect(state.cards.map((c) => c.seq)).toEqual([...state.cards.map((c) => c.seq)].sort((a, b) => a - b));
    expect(state.runId).toBe(RUN);
    expect(state.lastSeq).toBe(20);
    expect(state.elapsed).toEqual({ serverS: 754.2, receivedAt: 20 });
  });

  test("replaying the whole log twice gives the same state", () => {
    expect(run([...JOB_EVENTS, ...JOB_EVENTS])).toEqual(run());
  });

  test("a replay in the middle of the run (seq <= lastSeq) changes nothing", () => {
    const replayed = run([...JOB_EVENTS.slice(0, 10), ...JOB_EVENTS.slice(0, 10), ...JOB_EVENTS.slice(10)]);
    expect(replayed).toEqual(run());
  });

  test("a queued event sets queued; started sets running with every step pending", () => {
    const queued = run(JOB_EVENTS.slice(0, 1));
    expect(queued.phase).toBe("queued");
    const started = run(JOB_EVENTS.slice(0, 2));
    expect(started.phase).toBe("running");
    expect(started.steps).toHaveLength(6);
    expect(started.steps.every((s) => s.status === "pending")).toBe(true);
    expect(started.steps[0]).toEqual({ stepId: "size", text: "sizing the aircraft", status: "pending" });
  });

  test("step.index is 1-based: step 2 of 6 makes the first done and the second current", () => {
    const state = run(JOB_EVENTS.slice(0, 7)); // through seq 6, "Step 2 of 6"
    expect(state.steps.map((s) => s.status)).toEqual(["done", "current", "pending", "pending", "pending", "pending"]);
    expect(state.current).toEqual({ index: 2, total: 6, text: "picking parts" });
  });

  test("step 1 makes the first step current and none done", () => {
    const state = run(JOB_EVENTS.slice(0, 3));
    expect(state.steps.map((s) => s.status)).toEqual(["current", "pending", "pending", "pending", "pending", "pending"]);
    expect(state.steps[0]!.text).toBe("sizing the aircraft");
  });

  test("a critic loop back to sizing reopens the later steps", () => {
    const state = run(JOB_EVENTS.slice(0, 13)); // through seq 12, the second "size" step
    expect(state.steps[0]).toMatchObject({ status: "current", text: "sizing the aircraft (attempt 2 of up to 9)" });
    expect(state.steps.slice(1).every((s) => s.status === "pending")).toBe(true);
    expect(state.current).toMatchObject({ index: 1, total: 6 });
  });

  test("an out-of-range step index never throws: 0 and past-the-end leave a sane list", () => {
    const planned = JOB_EVENTS.slice(0, 2);
    const stepAt = (index: number): JobEvent => ({
      seq: 2, kind: "step", data: { step_id: "x", index, total: 6, label: "l", text: "odd", elapsed_s: 1, raw: "" },
    });
    const zero = run([...planned, stepAt(0)]);
    expect(zero.steps.map((s) => s.status)).toEqual(Array(6).fill("pending"));
    expect(zero.current).toEqual({ index: 0, total: 6, text: "odd" });
    const past = run([...planned, stepAt(9)]);
    expect(past.steps.map((s) => s.status)).toEqual(Array(6).fill("done"));
    expect(past.current).toMatchObject({ index: 9 });
  });

  test("a step that moves backward reopens the later ones and a skipped step marks the ones between done", () => {
    const planned = JOB_EVENTS.slice(0, 2);
    const stepAt = (seq: number, index: number): JobEvent => ({
      seq, kind: "step", data: { step_id: "x", index, total: 6, label: "l", text: `t${index}`, elapsed_s: 1, raw: "" },
    });
    const skipped = run([...planned, stepAt(2, 4)]);
    expect(skipped.steps.map((s) => s.status)).toEqual(["done", "done", "done", "current", "pending", "pending"]);
    const back = run([...planned, stepAt(2, 4), stepAt(3, 2)]);
    expect(back.steps.map((s) => s.status)).toEqual(["done", "current", "pending", "pending", "pending", "pending"]);
  });

  test("with no plan, index and total alone drive current", () => {
    const state = run([{ seq: 0, kind: "step", data: { step_id: "x", index: 3, total: 5, label: "l", text: "doing x", elapsed_s: 1, raw: "" } }]);
    expect(state.steps).toEqual([]);
    expect(state.current).toEqual({ index: 3, total: 5, text: "doing x" });
  });

  test("step.raw and log.text feed the log, in order, with their seq", () => {
    const state = run(JOB_EVENTS.slice(0, 4));
    expect(state.log).toEqual([
      { seq: 2, text: "run_sizing (iteration 0, overrides none)", isStepLine: true },
      { seq: 3, text: "<img src=x onerror=alert(1)>", isStepLine: false },
    ]);
  });

  test("a stage sets the run id and a null card adds no card", () => {
    const state = run(JOB_EVENTS.slice(0, 5)); // seq 4 is the null-card stage
    expect(state.runId).toBe(RUN);
    expect(state.cards).toEqual([]);
  });

  test("elapsed comes from events that carry it, and from clock actions", () => {
    let state = run(JOB_EVENTS.slice(0, 3));
    expect(state.elapsed).toEqual({ serverS: 0.4, receivedAt: 2 });
    state = progressReducer(state, { type: "clock", elapsedS: 99, at: 1234 });
    expect(state.elapsed).toEqual({ serverS: 99, receivedAt: 1234 });
  });

  test("connection actions replace the connection state, even after the end", () => {
    const state = progressReducer(run(), { type: "connection", state: { kind: "closed" } });
    expect(state.connection).toEqual({ kind: "closed" });
    expect(state.phase).toBe("ended");
  });
});

describe("the log cap", () => {
  test("keeps the newest lines (the server's 500 plus its marker) and counts the rest", () => {
    const events = Array.from({ length: 600 }, (_, i) => logEvent(i));
    const state = run(events);
    expect(SERVER_LOG_EVENTS_MAX).toBe(500);
    expect(MAX_LOG_LINES).toBe(501);
    expect(state.log).toHaveLength(501);
    expect(state.logDropped).toBe(99);
    expect(state.log[0]!.seq).toBe(99);
    expect(state.log.at(-1)!.seq).toBe(599);
  });

  test("step lines are kept besides the server's 500 logs and its marker: the first log stays, nothing dropped", () => {
    const stepEvent = (seq: number, index: number): JobEvent => ({
      seq, kind: "step",
      data: { step_id: `s${index}`, index, total: 3, label: "l", text: `step ${index}`, elapsed_s: 0, raw: `raw ${index}` },
    });
    const logAt = (seq: number, n: number): JobEvent => ({ seq, kind: "log", data: { text: `line ${n}`, elapsed_s: null } });
    // 501 log events (the server's 500 plus its omitted marker) with three step lines among them, in seq order.
    const events: JobEvent[] = [
      stepEvent(0, 1),
      ...Array.from({ length: 250 }, (_, n) => logAt(1 + n, n)),
      stepEvent(251, 2),
      ...Array.from({ length: 251 }, (_, n) => logAt(252 + n, 250 + n)),
      stepEvent(503, 3),
    ];
    const state = run(events);
    expect(state.logDropped).toBe(0);
    expect(state.log).toHaveLength(SERVER_LOG_EVENTS_MAX + 1 + 3);
    expect(state.log.find((line) => line.text.startsWith("line "))!.text).toBe("line 0");
    expect(state.log.filter((line) => line.text.startsWith("raw "))).toHaveLength(3);
  });

  test("past the cap only log lines are dropped; step lines stay", () => {
    const events: JobEvent[] = [
      { seq: 0, kind: "step", data: { step_id: "a", index: 1, total: 1, label: "l", text: "a", elapsed_s: 0, raw: "raw a" } },
      ...Array.from({ length: MAX_LOG_LINES + 10 }, (_, n): JobEvent => ({ seq: 1 + n, kind: "log", data: { text: `line ${n}`, elapsed_s: null } })),
    ];
    const state = run(events);
    expect(state.logDropped).toBe(10);
    expect(state.log[0]!.text).toBe("raw a");
    expect(state.log[1]!.text).toBe("line 10");
  });

  test("500 log lines plus the server's omitted marker keep the first line and drop nothing", () => {
    const state = run(Array.from({ length: SERVER_LOG_EVENTS_MAX + 1 }, (_, i) => logEvent(i)));
    expect([state.log.length, state.logDropped, state.log[0]!.seq]).toEqual([501, 0, 0]);
  });
});

describe("how a run ends", () => {
  test("an error event ends the run as failed with the server's message", () => {
    const state = run([
      ...JOB_EVENTS.slice(0, 6),
      { seq: 6, kind: "error", data: { error: "internal", message: "The design failed unexpectedly; details are in the server log.", elapsed_s: 41 } },
    ]);
    expect(state.phase).toBe("ended");
    expect(state.outcome).toMatchObject({ kind: "failed", code: "internal", message: "The design failed unexpectedly; details are in the server log." });
    expect(endedHeading(state.outcome!)).toBe("Design failed");
    expect(state.elapsed?.serverS).toBe(41);
  });

  test("an error outcome keeps the run id from the earlier stage events (F4)", () => {
    const state = run([
      ...JOB_EVENTS.slice(0, 6),
      { seq: 6, kind: "error", data: { error: "internal", message: "x", elapsed_s: null } },
    ]);
    expect(state.outcome).toMatchObject({ kind: "failed", runId: RUN });
  });

  test("an error before any stage leaves the run id null", () => {
    const state = run([{ seq: 0, kind: "error", data: { error: "not_started", message: "x", elapsed_s: null } }]);
    expect(state.outcome).toMatchObject({ runId: null });
    expect(state.runId).toBeNull();
  });

  test("a done sets the run id and marks the current step done only when finished", () => {
    const finished = run();
    expect(finished.steps.every((s) => s.status === "done")).toBe(true);
    const question = run([
      ...JOB_EVENTS.slice(0, 3),
      { seq: 3, kind: "done", data: { run_id: null, status: "clarification", status_label: "Needs more information", message: "Which?", elapsed_s: null } },
    ]);
    expect(question.outcome).toMatchObject({ kind: "question", message: "Which?" });
    expect(question.steps.map((s) => s.status)).toEqual(["stopped", "pending", "pending", "pending", "pending", "pending"]);
  });

  test("a finished run marks every step done, even one it never reported", () => {
    const skipped = run([...JOB_EVENTS.slice(0, 17), JOB_EVENTS[20]!]); // no step 6, straight to done
    expect(skipped.steps.map((s) => s.status)).toEqual(["done", "done", "done", "done", "done", "done"]);
  });

  test("a failed or lost run marks the current step stopped and leaves later steps pending", () => {
    const failed = run([
      ...JOB_EVENTS.slice(0, 7),
      { seq: 7, kind: "error", data: { error: "internal", message: "x", elapsed_s: null } },
    ]);
    expect(failed.steps.map((s) => s.status)).toEqual(["done", "stopped", "pending", "pending", "pending", "pending"]);
    const lost = progressReducer(run(JOB_EVENTS.slice(0, 7)), {
      type: "outcome", outcome: { kind: "lost", jobId: "j1", runId: null, message: "gone" },
    });
    expect(lost.steps.map((s) => s.status)).toEqual(["done", "stopped", "pending", "pending", "pending", "pending"]);
    expect(lost.steps.some((s) => s.status === "current")).toBe(false);
  });

  test("events and clocks after the outcome are ignored", () => {
    const ended = run();
    expect(progressReducer(ended, { type: "event", event: logEvent(21), at: 99 })).toBe(ended);
    expect(progressReducer(ended, { type: "clock", elapsedS: 1, at: 99 })).toBe(ended);
  });

  test("an outcome action ends the run, using the state's run id when the outcome has none", () => {
    const state = progressReducer(run(JOB_EVENTS.slice(0, 6)), {
      type: "outcome",
      outcome: { kind: "lost", jobId: "j1", runId: null, message: "gone" },
    });
    expect(state.phase).toBe("ended");
    expect(state.outcome).toEqual({ kind: "lost", jobId: "j1", runId: RUN, message: "gone" });
  });

  test("a second outcome does not replace the first", () => {
    const ended = run();
    const again = progressReducer(ended, { type: "outcome", outcome: { kind: "lost", jobId: "j1", runId: null, message: "gone" } });
    expect(again).toBe(ended);
  });
});

describe("ordering and purity", () => {
  test("an event at or below lastSeq returns the same state", () => {
    const state = run(JOB_EVENTS.slice(0, 5));
    expect(progressReducer(state, { type: "event", event: JOB_EVENTS[2]!, at: 50 })).toBe(state);
  });

  test("returns a new object for every applied action", () => {
    const state = run(JOB_EVENTS.slice(0, 3));
    const next = progressReducer(state, { type: "connection", state: { kind: "live" } });
    expect(next).not.toBe(state);
  });

  test("never mutates its input", () => {
    let state = deepFreeze(initProgress("j1"));
    for (const [i, event] of JOB_EVENTS.entries()) {
      state = deepFreeze(progressReducer(state, { type: "event", event: deepFreeze(structuredClone(event)), at: i }));
    }
    state = deepFreeze(progressReducer(initProgress("j1"), { type: "clock", elapsedS: 1, at: 1 }));
    expect(state.elapsed).toEqual({ serverS: 1, receivedAt: 1 });
  });
});
