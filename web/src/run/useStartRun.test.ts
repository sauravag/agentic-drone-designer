import { act, renderHook } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { BAD_RESPONSE_MESSAGE, NETWORK_ERROR_MESSAGE, SERVER_FAULT_MESSAGE } from "../api/client";
import type { RunRequestBody } from "../api/types";
import { fakeFetch, type FakeCall, type FakeRoute } from "../test/fakeFetch";
import { SCHEMA } from "../test/fixtures";
import { ALREADY_STARTING_MESSAGE, postRun, useStartRun, type StartOutcome } from "./useStartRun";

const RUNS_ROUTE = "POST /api/runs";
const BODY: RunRequestBody = {
  requirements: { ...SCHEMA.defaults },
  depth: "quick",
  parse_notes: ["Cruise speed not stated: assumed 18 m/s."],
  source: "description",
};
const FPV = "FPV quadcopters are not designed here yet. Would a fixed-wing do?";
const STARTED: FakeRoute = { status: 202, json: { job_id: "j1", clarification: null } };

const SIGNAL = new AbortController().signal;
const send = () => postRun(BODY);

afterEach(() => {
  vi.unstubAllGlobals();
});

async function startOnce(): Promise<StartOutcome> {
  const { result } = renderHook(() => useStartRun(vi.fn()));
  let outcome: StartOutcome | undefined;
  await act(async () => {
    outcome = await result.current.start(send, SIGNAL);
  });
  expect(result.current.busy).toBe(false);
  return outcome!;
}

async function startWith(route: FakeRoute): Promise<{ outcome: StartOutcome; calls: FakeCall[] }> {
  const { calls } = fakeFetch({ [RUNS_ROUTE]: route });
  return { outcome: await startOnce(), calls };
}

test("posts the sheet and returns the job id", async () => {
  const { outcome, calls } = await startWith(STARTED);

  expect(outcome).toEqual({ kind: "started", jobId: "j1" });
  expect(calls).toHaveLength(1);
  expect(calls[0]!.method).toBe("POST");
  expect(calls[0]!.path).toBe("/api/runs");
  expect(calls[0]!.body).toEqual(BODY);
});

test("an FPV clarification comes back as a question", async () => {
  const { outcome } = await startWith({ status: 200, json: { job_id: null, clarification: FPV } });
  expect(outcome).toEqual({ kind: "clarification", text: FPV });
});

test("409 and 422 come back as failed with details", async () => {
  const busy = "A design is already running; wait for it to finish.";
  const first = await startWith({ status: 409, json: { error: "busy", message: busy, field_errors: [] } });
  expect(first.outcome).toEqual({ kind: "failed", message: busy, details: [] });

  const notStarted = "The design worker is not running.";
  const second = await startWith({ status: 409, json: { error: "not_started", message: notStarted } });
  expect(second.outcome).toEqual({ kind: "failed", message: notStarted, details: [] });

  const fieldErrors = ["endurance_hours: must be at most 24", "wing_material: EPP needs a hand launch"];
  const third = await startWith({
    status: 422,
    json: { error: "invalid_requirements", message: "Some values are not accepted.", field_errors: fieldErrors },
  });
  expect(third.outcome).toEqual({ kind: "failed", message: "Some values are not accepted.", details: fieldErrors });
});

test("a server that is down comes back as failed with the network message", async () => {
  fakeFetch({});
  expect(await startOnce()).toEqual({ kind: "failed", message: NETWORK_ERROR_MESSAGE, details: [] });
});

test("an answer with neither a job nor a question is failed, never started", async () => {
  const { outcome } = await startWith({ status: 202, json: { job_id: null, clarification: null } });
  expect(outcome).toEqual({ kind: "failed", message: BAD_RESPONSE_MESSAGE, details: [] });
});

test("is busy while posting and ignores a second start", async () => {
  // Arrange: the routed fetch answers only once the gate opens.
  const { calls } = fakeFetch({ [RUNS_ROUTE]: STARTED });
  const routed = globalThis.fetch;
  let open: () => void = () => undefined;
  const gate = new Promise<void>((resolve) => {
    open = resolve;
  });
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const response = routed(input, init);
    await gate;
    return response;
  });
  const { result } = renderHook(() => useStartRun(vi.fn()));

  // Act: two presses before the first answer.
  let first: Promise<StartOutcome> | undefined;
  let second: StartOutcome | undefined;
  await act(async () => {
    first = result.current.start(send, SIGNAL);
    second = await result.current.start(send, SIGNAL);
  });

  // Assert
  expect(result.current.busy).toBe(true);
  expect(second).toEqual({ kind: "failed", message: ALREADY_STARTING_MESSAGE, details: [] });
  let outcome: StartOutcome | undefined;
  await act(async () => {
    open();
    outcome = await first;
  });
  expect(outcome).toEqual({ kind: "started", jobId: "j1" });
  expect(result.current.busy).toBe(false);
  expect(calls).toHaveLength(1);
});

test("a 500 comes back as failed with a readable message", async () => {
  const page = await startWith({ status: 500, text: "<html><body>Internal Server Error</body></html>" });
  expect(page.outcome).toEqual({ kind: "failed", message: SERVER_FAULT_MESSAGE, details: [] });

  const envelope = await startWith({ status: 500, json: { error: "internal", message: "The run service crashed." } });
  expect(envelope.outcome).toEqual({ kind: "failed", message: "The run service crashed.", details: [] });
});

test("an unexpected error is logged, then reported with the generic message", async () => {
  // Arrange: an error that is not an ApiRequestError (the client re-throws aborts as they are).
  const unexpected = new DOMException("The operation was aborted.", "AbortError");
  vi.stubGlobal("fetch", () => Promise.reject(unexpected));
  const logged = vi.spyOn(console, "error").mockImplementation(() => undefined);

  // Act
  const outcome = await startOnce();

  // Assert
  expect(outcome).toEqual({ kind: "failed", message: BAD_RESPONSE_MESSAGE, details: [] });
  expect(logged).toHaveBeenCalledWith("Unexpected failure talking to the API:", unexpected);
  logged.mockRestore();
});

test("a start that is left settles unaborted, frees the next at once, and is reported once settled", async () => {
  // Arrange: two starts, the first still on its way.
  let answer: (value: { job_id: string; clarification: null }) => void = () => undefined;
  const first = vi.fn(() => new Promise<{ job_id: string; clarification: null }>((resolve) => { answer = resolve; }));
  const onLeft = vi.fn();
  const { result } = renderHook(() => useStartRun(onLeft));
  const controller = new AbortController();
  let outcome: Promise<StartOutcome> | undefined;
  act(() => { outcome = result.current.start(first, controller.signal); });
  expect(result.current.busy).toBe(true);

  // Act: the person leaves.
  act(() => { controller.abort(); });

  // Assert
  expect([result.current.busy, result.current.isStarting()]).toEqual([false, false]);
  expect(onLeft).not.toHaveBeenCalled(); // the server may not have it yet
  let second: Promise<StartOutcome> | undefined;
  act(() => { second = result.current.start(() => new Promise(() => undefined), SIGNAL); });
  await act(async () => { answer({ job_id: "j1", clarification: null }); });
  expect(await outcome).toEqual({ kind: "left" });
  expect(onLeft).toHaveBeenCalledOnce();
  expect(result.current.busy).toBe(true); // the second is not ended by the first's late answer
  expect(second).toBeDefined();
});

test("a left start that fails is reported too: the server may have taken it before the line broke", async () => {
  const onLeft = vi.fn();
  const { result } = renderHook(() => useStartRun(onLeft));
  const controller = new AbortController();
  fakeFetch({});
  let outcome: StartOutcome | undefined;
  await act(async () => {
    const started = result.current.start(send, controller.signal);
    controller.abort();
    outcome = await started;
  });
  expect(outcome).toEqual({ kind: "left" });
  expect(onLeft).toHaveBeenCalledOnce();
});

test("the post is sent without a signal, so leaving cannot abort it", async () => {
  const { calls } = await startWith(STARTED);
  expect(calls[0]!.init.signal).toBeUndefined();
});
