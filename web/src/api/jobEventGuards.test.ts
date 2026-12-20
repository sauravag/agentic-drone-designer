import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";

import { JOB_EVENTS, RAW_JOB_EVENTS, sseBody } from "../test/fixtures";
import { BAD_RESPONSE_MESSAGE } from "./client";
import { asActiveJobs, asRunStatus, readStreamMessage, resetWarnedKinds, toStreamItem } from "./jobEventGuards";

const BAD_TERMINAL = { error: "bad_response", message: BAD_RESPONSE_MESSAGE, elapsed_s: null };

beforeEach(() => resetWarnedKinds());
afterEach(() => vi.restoreAllMocks());

function message(id: string | null, event: string, data: unknown) {
  return { id, event, data: typeof data === "string" ? data : JSON.stringify(data) };
}

describe("toStreamItem", () => {
  test("reads every event of the fixture", () => {
    expect(JOB_EVENTS).toHaveLength(RAW_JOB_EVENTS.length);
    expect(JOB_EVENTS.map((e) => e.seq)).toEqual(RAW_JOB_EVENTS.map((e) => e.seq));
    expect(JOB_EVENTS.at(-1)).toMatchObject({ kind: "done", data: { status_label: "Works", elapsed_s: 754.2 } });
  });

  test("a clock block has no seq", () => {
    expect(toStreamItem({ id: null, event: "clock", data: '{"elapsed_s": 12.5}' })).toEqual({ kind: "clock", elapsed_s: 12.5 });
  });

  test("a clock block with a bad reading is skipped", () => {
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    expect(toStreamItem({ id: null, event: "clock", data: '{"elapsed_s": "soon"}' })).toBeNull();
  });

  test("an unknown kind is skipped, not fatal, and warns once per kind", () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    expect(toStreamItem({ id: "3", event: "progress_v2", data: "{}" })).toBeNull();
    expect(toStreamItem({ id: "4", event: "progress_v2", data: "{}" })).toBeNull();
    expect(warn).toHaveBeenCalledTimes(1);
    warn.mockRestore();
  });

  test("an older server's events take the defaults", () => {
    expect(toStreamItem({ id: "1", event: "started", data: "{}" })).toEqual({ seq: 1, kind: "started", data: { steps: [] } });
    expect(toStreamItem(message("9", "done", { run_id: "r", status: "converged", message: null }))).toMatchObject({
      data: { status_label: "converged", elapsed_s: null },
    });
    expect(toStreamItem(message("5", "stage", { run_id: "r", name: "sizing.json" }))).toEqual({
      seq: 5, kind: "stage", data: { run_id: "r", name: "sizing.json", card: null },
    });
    expect(toStreamItem(message("6", "log", { text: "hi" }))).toEqual({ seq: 6, kind: "log", data: { text: "hi", elapsed_s: null } });
    expect(toStreamItem(message("7", "error", { error: "internal", message: "Boom" }))).toEqual({
      seq: 7, kind: "error", data: { error: "internal", message: "Boom", elapsed_s: null },
    });
  });

  test("unknown keys are dropped", () => {
    expect(toStreamItem(message("2", "queued", { position: 1, extra: "x" }))).toEqual({ seq: 2, kind: "queued", data: { position: 1 } });
  });

  test("a malformed done becomes a bad_response error so the view never waits", () => {
    expect(toStreamItem({ id: "x", event: "done", data: "{" })).toEqual({
      seq: Number.MAX_SAFE_INTEGER, kind: "error", data: BAD_TERMINAL,
    });
    expect(toStreamItem(message("20", "done", { run_id: 5, status: "converged" }))).toEqual({ seq: 20, kind: "error", data: BAD_TERMINAL });
    expect(toStreamItem(message("21", "error", { error: ["x"], message: "m" }))).toEqual({ seq: 21, kind: "error", data: BAD_TERMINAL });
  });

  test("a malformed non-terminal event is skipped", () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    expect(toStreamItem(message("3", "step", { step_id: "size" }))).toBeNull();
    expect(toStreamItem({ id: "4", event: "log", data: "{" })).toBeNull();
    expect(toStreamItem(message("-1", "queued", { position: 0 }))).toBeNull();
    expect(toStreamItem(message("1.5", "queued", { position: 0 }))).toBeNull();
    expect(toStreamItem(message(null, "queued", { position: 0 }))).toBeNull();
    warn.mockRestore();
  });

  test("a card with a list where a string belongs is dropped, the event kept", () => {
    const card = { stage: "size", title: "Sizing", tone: "info", headline: "h", lines: [{ label: "MTOW", value: [1] }], notes: [] };
    expect(toStreamItem(message("5", "stage", { run_id: "r", name: "sizing.json", card }))).toEqual({
      seq: 5, kind: "stage", data: { run_id: "r", name: "sizing.json", card: null },
    });
  });

  test("a card with an unknown tone reads as info; one with non-list notes is dropped", () => {
    const card = { stage: "s", title: "T", tone: "loud", headline: "h", lines: [], notes: [] };
    expect(toStreamItem(message("5", "stage", { run_id: "r", name: "n", card }))).toMatchObject({
      data: { card: { ...card, tone: "info" } },
    });
    expect(toStreamItem(message("6", "stage", { run_id: "r", name: "n", card: { ...card, tone: "ok", notes: "x" } })))
      .toMatchObject({ data: { card: null } });
  });

  test("a step whose text is a list drops that step only", () => {
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    const step = { step_id: "a", index: 1, total: 2, text: ["x"], label: "l", elapsed_s: 1, raw: "r" };
    expect(toStreamItem(message("2", "step", step))).toBeNull();
  });

  test("planned steps with a bad entry are skipped one by one", () => {
    const steps = [{ step_id: "a", text: "A" }, { step_id: "b", text: ["x"] }, { step_id: "c", text: "C" }];
    expect(toStreamItem(message("1", "started", { steps }))).toEqual({
      seq: 1, kind: "started", data: { steps: [{ step_id: "a", text: "A" }, { step_id: "c", text: "C" }] },
    });
  });

  test("a non-object payload is malformed", () => {
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    expect(toStreamItem({ id: "1", event: "queued", data: "[1]" })).toBeNull();
    expect(toStreamItem({ id: "1", event: "done", data: "null" })).toMatchObject({ kind: "error", data: BAD_TERMINAL });
  });
});

describe("readStreamMessage (the seq a dropped message still carries)", () => {
  test("a dropped message with a valid id keeps its seq", () => {
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    expect(readStreamMessage({ id: "3", event: "progress_v2", data: "{}" })).toEqual({ item: null, seq: 3 });
    expect(readStreamMessage(message("4", "step", { step_id: "x" }))).toEqual({ item: null, seq: 4 });
  });

  test("a dropped message without a valid id has no seq", () => {
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    expect(readStreamMessage({ id: null, event: "progress_v2", data: "{}" })).toEqual({ item: null, seq: null });
    expect(readStreamMessage({ id: "abc", event: "queued", data: "{}" })).toEqual({ item: null, seq: null });
  });

  test("a bad-id terminal has the sentinel seq on its item and no seq of its own", () => {
    expect(readStreamMessage({ id: "x", event: "done", data: "{" })).toEqual({
      item: { seq: Number.MAX_SAFE_INTEGER, kind: "error", data: BAD_TERMINAL }, seq: null,
    });
  });

  test("a good event and a clock block", () => {
    expect(readStreamMessage(message("1", "started", {}))).toEqual({ item: { seq: 1, kind: "started", data: { steps: [] } }, seq: 1 });
    expect(readStreamMessage({ id: null, event: "clock", data: '{"elapsed_s": 2}' })).toEqual({
      item: { kind: "clock", elapsed_s: 2 }, seq: null,
    });
  });
});

describe("sseBody", () => {
  test("formats events the way format_sse does, then the tail", () => {
    const body = sseBody([{ seq: 0, kind: "queued", data: { position: 0 } }], ": keep-alive\n\n");
    expect(body).toBe('id: 0\nevent: queued\ndata: {"position":0}\n\n: keep-alive\n\n');
  });
});

describe("asActiveJobs", () => {
  test("active jobs: an unknown state is left out", () => {
    const row = { job_id: "j1", state: "running", run_id: "r1", mission_name: "Coast" };
    const jobs = asActiveJobs({ jobs: [row, { ...row, job_id: "j2", state: "queued", run_id: null }, { ...row, job_id: "j3", state: "paused" }] });
    expect(jobs.map((j) => [j.job_id, j.state, j.run_id])).toEqual([["j1", "running", "r1"], ["j2", "queued", null]]);
  });

  test("a body without a jobs list is bad", () => {
    expect(() => asActiveJobs({})).toThrow(BAD_RESPONSE_MESSAGE);
    expect(() => asActiveJobs({ jobs: "x" })).toThrow(BAD_RESPONSE_MESSAGE);
  });
});

describe("asRunStatus", () => {
  test("run status reads the verdict label when the run has one", () => {
    const raw = { run_id: "r", status: "converged", message: null, summary: { verdict: { label: "Works" } } };
    expect(asRunStatus(raw)).toEqual({ run_id: "r", status: "converged", status_label: "Works", message: null });
  });

  test("run status has a null label without a summary", () => {
    expect(asRunStatus({ run_id: "r", status: "running", message: "m", summary: null }))
      .toEqual({ run_id: "r", status: "running", status_label: null, message: "m" });
    expect(asRunStatus({ run_id: "r", status: "error" })).toMatchObject({ status_label: null, message: null });
  });

  test("run status rejects a body without a run id", () => {
    expect(() => asRunStatus({ status: "x" })).toThrow(BAD_RESPONSE_MESSAGE);
  });
});

describe("hostile input", () => {
  test("a clock message never advances seq, even with an id", () => {
    expect(readStreamMessage({ id: "5", event: "clock", data: '{"elapsed_s": 1}' })).toEqual({
      item: { kind: "clock", elapsed_s: 1 }, seq: null,
    });
  });

  test("an id beyond the safe integers is not a seq", () => {
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    expect(readStreamMessage(message("9007199254740992", "queued", { position: 0 }))).toEqual({ item: null, seq: null });
    expect(readStreamMessage(message("9007199254740991", "queued", { position: 0 })).seq).toBe(Number.MAX_SAFE_INTEGER);
  });

  test("a leading-zero id is rejected: the server never writes one", () => {
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    expect(readStreamMessage(message("007", "queued", { position: 0 }))).toEqual({ item: null, seq: null });
    expect(readStreamMessage(message("0", "queued", { position: 0 })).seq).toBe(0);
  });

  test("__proto__ keys do not pollute and are dropped", () => {
    const text = '{"__proto__": {"polluted": true}, "position": 1, "constructor": {"prototype": {"polluted": true}}}';
    const read = readStreamMessage({ id: "2", event: "queued", data: text });
    expect(read.item).toEqual({ seq: 2, kind: "queued", data: { position: 1 } });
    expect(({} as Record<string, unknown>).polluted).toBeUndefined();
  });

  test("an event named after an Object.prototype member is unknown", () => {
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    expect(toStreamItem({ id: "1", event: "constructor", data: "{}" })).toBeNull();
    expect(toStreamItem({ id: "1", event: "__proto__", data: "{}" })).toBeNull();
  });

  test("very deep nesting is a malformed event, not a crash", () => {
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    const deep = "[".repeat(200_000) + "]".repeat(200_000);
    expect(toStreamItem({ id: "1", event: "log", data: deep })).toBeNull();
    expect(toStreamItem({ id: "2", event: "done", data: deep })).toMatchObject({ kind: "error", data: BAD_TERMINAL });
  });

  test("a very long string is kept whole (the server caps it, the guard does not)", () => {
    const text = "x".repeat(2_000_000);
    expect(toStreamItem(message("1", "log", { text }))).toMatchObject({ data: { text } });
  });

  test("the warning for an unknown kind is capped at 80 characters of the kind", () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    toStreamItem({ id: "1", event: "k".repeat(5000), data: "{}" });
    expect(warn.mock.calls[0]![0]).toBe(`Ignoring an unknown job event kind: ${"k".repeat(80)}`);
  });

  test("resetWarnedKinds lets a kind warn again", () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    toStreamItem({ id: "1", event: "later", data: "{}" });
    resetWarnedKinds();
    toStreamItem({ id: "2", event: "later", data: "{}" });
    expect(warn).toHaveBeenCalledTimes(2);
  });
});

describe("asActiveJobs with one bad row", () => {
  test("one malformed row drops only that row", () => {
    const row = { job_id: "j1", state: "running", run_id: "r1", mission_name: "Coast" };
    const jobs = asActiveJobs({ jobs: [row, { job_id: 7 }, "junk", null, { ...row, job_id: "j2" }] });
    expect(jobs.map((j) => j.job_id)).toEqual(["j1", "j2"]);
  });
});
