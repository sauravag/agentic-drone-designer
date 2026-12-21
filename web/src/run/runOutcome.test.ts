import { describe, expect, test } from "vitest";

import type { RunStatusBody, TerminalEvent } from "../api/types";
import { FAILED_ROW_MESSAGE, RUN_PAGE } from "../test/fixtures";
import {
  DESIGN_FAILED_MESSAGE,
  endedHeading,
  INTERRUPTED_CODE,
  INTERRUPTED_MESSAGE,
  outcomeFromRunStatus,
  outcomeOfListedRun,
  outcomeFromTerminal,
  QUESTION_FALLBACK,
  type RunOutcome,
  unknownStatusMessage,
} from "./runOutcome";

const JOB = "j1";
const RUN = "20261219T101500Z-g1-demo";

function done(overrides: Partial<Extract<TerminalEvent, { kind: "done" }>["data"]> = {}): TerminalEvent {
  return {
    seq: 9,
    kind: "done",
    data: { run_id: RUN, status: "converged", status_label: "Works", message: null, elapsed_s: 12.5, ...overrides },
  };
}

function runStatus(overrides: Partial<RunStatusBody>): RunStatusBody {
  return { run_id: RUN, status: "converged", status_label: "Works", message: null, ...overrides };
}

describe("constants", () => {
  test("hold the words the plan fixes", () => {
    expect(DESIGN_FAILED_MESSAGE).toBe("The design stopped before it finished; details are in the server log.");
    expect(QUESTION_FALLBACK).toBe("The agent needs more information to design this.");
    expect(INTERRUPTED_MESSAGE).toBe("The server stopped before this run finished.");
  });
});

describe("outcomeFromTerminal", () => {
  test("an error event is failed, with the server's code and message and no run id", () => {
    const event: TerminalEvent = { seq: 3, kind: "error", data: { error: "not_started", message: "No toolchain.", elapsed_s: 2 } };
    expect(outcomeFromTerminal(JOB, event)).toEqual({
      kind: "failed", jobId: JOB, runId: null, code: "not_started", message: "No toolchain.", elapsedS: 2,
    });
  });

  test("a done event is finished and carries the label, message and elapsed seconds", () => {
    expect(outcomeFromTerminal(JOB, done({ message: "Close call." }))).toEqual({
      kind: "finished", jobId: JOB, runId: RUN, status: "converged", statusLabel: "Works", message: "Close call.", elapsedS: 12.5,
    });
  });

  test("a clarification done is a question with the agent's words", () => {
    const outcome = outcomeFromTerminal(JOB, done({ status: "clarification", message: "Which payload?" }));
    expect(outcome).toEqual({ kind: "question", jobId: JOB, runId: RUN, message: "Which payload?" });
  });

  test("a clarification done with no words falls back, and may have no run", () => {
    const outcome = outcomeFromTerminal(JOB, done({ status: "clarification", run_id: null }));
    expect(outcome).toEqual({ kind: "question", jobId: JOB, runId: null, message: QUESTION_FALLBACK });
  });

  test("a done with status error is design_failed, with a fallback message", () => {
    expect(outcomeFromTerminal(JOB, done({ status: "error" }))).toEqual({
      kind: "failed", jobId: JOB, runId: RUN, code: "design_failed", message: DESIGN_FAILED_MESSAGE, elapsedS: 12.5,
    });
  });

  test("a done with a status this page does not know is lost, naming the raw status (as the 404 path does)", () => {
    expect(outcomeFromTerminal(JOB, done({ status: "mystery", status_label: "Mystery" }))).toEqual({
      kind: "lost", jobId: JOB, runId: RUN, message: unknownStatusMessage("mystery"),
    });
  });

  test("a done with no run id is design_failed and keeps the server's message", () => {
    const outcome = outcomeFromTerminal(JOB, done({ run_id: null, message: "Nothing came out." }));
    expect(outcome).toMatchObject({ kind: "failed", runId: null, code: "design_failed", message: "Nothing came out." });
  });
});

describe("outcomeFromRunStatus", () => {
  test("a run that is still running gives no outcome", () => {
    expect(outcomeFromRunStatus(JOB, runStatus({ status: "running" }))).toBeNull();
  });

  test("an interrupted run reads Design interrupted, in the server's-gone words (as from history)", () => {
    const outcome = outcomeFromRunStatus(JOB, runStatus({ status: "interrupted" }));
    expect(outcome).toEqual({
      kind: "failed", jobId: JOB, runId: RUN, code: INTERRUPTED_CODE, message: INTERRUPTED_MESSAGE, elapsedS: null,
    });
    expect(endedHeading(outcome!)).toBe("Design interrupted");
  });

  test("an error run is design_failed with the stored message or the fallback", () => {
    expect(outcomeFromRunStatus(JOB, runStatus({ status: "error", message: "Boom." }))).toEqual({
      kind: "failed", jobId: JOB, runId: RUN, code: "design_failed", message: "Boom.", elapsedS: null,
    });
    expect(outcomeFromRunStatus(JOB, runStatus({ status: "error" }))).toMatchObject({ message: DESIGN_FAILED_MESSAGE });
  });

  test("a status that produced a design is finished, using the label or else the status", () => {
    expect(outcomeFromRunStatus(JOB, runStatus({}))).toEqual({
      kind: "finished", jobId: JOB, runId: RUN, status: "converged", statusLabel: "Works", message: null, elapsedS: null,
    });
    for (const status of ["converged_sitl_failed", "not_converged", "ok"]) {
      expect(outcomeFromRunStatus(JOB, runStatus({ status, status_label: null }))).toMatchObject({
        kind: "finished", status, statusLabel: status,
      });
    }
  });

  test("a clarification run is a question, with its message or the fallback", () => {
    expect(outcomeFromRunStatus(JOB, runStatus({ status: "clarification", message: "What payload?" }))).toEqual({
      kind: "question", jobId: JOB, runId: RUN, message: "What payload?",
    });
    expect(outcomeFromRunStatus(JOB, runStatus({ status: "clarification" }))).toMatchObject({ message: QUESTION_FALLBACK });
  });

  test("a status this page does not know never reads as finished: it is lost, naming the raw status", () => {
    const outcome = outcomeFromRunStatus(JOB, runStatus({ status: "mystery", status_label: "Looks fine" }));
    expect(outcome).toEqual({ kind: "lost", jobId: JOB, runId: RUN, message: "The server reported status mystery." });
    expect(unknownStatusMessage("x")).toBe("The server reported status x.");
  });
});

describe("outcomeOfListedRun", () => {
  test("an earlier run reads as its outcome, with no job", () => {
    const [coast, ridge, odd] = RUN_PAGE.items;
    expect(outcomeOfListedRun(coast!)).toEqual({ kind: "finished", jobId: null, runId: coast!.run_id, status: "converged",
      statusLabel: "Works", message: null, elapsedS: null });
    expect(endedHeading(outcomeOfListedRun(ridge!)!)).toBe("Design failed");
    expect(outcomeOfListedRun(ridge!)).toEqual({
      kind: "failed", jobId: null, runId: ridge!.run_id, code: "design_failed", message: FAILED_ROW_MESSAGE, elapsedS: null,
    });
    expect(outcomeOfListedRun({ ...ridge!, message: null })).toMatchObject({ message: DESIGN_FAILED_MESSAGE });
    expect(outcomeOfListedRun(odd!)).toMatchObject({ kind: "lost", message: "The server reported status mystery." });
    expect(outcomeOfListedRun({ ...coast!, status: "running" })).toBeNull();
  });

  test("a clarification row reads as a question with the fallback words and the row's run", () => {
    const coast = RUN_PAGE.items[0]!;
    expect(outcomeOfListedRun({ ...coast, status: "clarification" })).toEqual({
      kind: "question", jobId: null, runId: coast.run_id, message: QUESTION_FALLBACK,
    });
    expect(outcomeOfListedRun({ ...coast, status: "clarification", message: "What payload?" })).toMatchObject({
      kind: "question", message: "What payload?",
    });
  });

  test("an interrupted run reads Design interrupted with the server-stopped sentence", () => {
    const coast = RUN_PAGE.items[0]!;
    const outcome = outcomeOfListedRun({ ...coast, status: "interrupted", status_label: "Interrupted" });
    expect(INTERRUPTED_CODE).toBe("interrupted");
    expect(outcome).toEqual({
      kind: "failed", jobId: null, runId: coast.run_id, code: INTERRUPTED_CODE, message: INTERRUPTED_MESSAGE, elapsedS: null,
    });
    expect(endedHeading(outcome!)).toBe("Design interrupted");
  });
});

describe("endedHeading", () => {
  const base = { jobId: JOB, runId: null };
  const cases: [string, RunOutcome, string][] = [
    ["finished", { kind: "finished", jobId: JOB, runId: RUN, status: "converged", statusLabel: "Works", message: null, elapsedS: null }, "Design finished: Works"],
    ["question", { ...base, kind: "question", message: "?" }, "The design needs more information"],
    ["failed", { ...base, kind: "failed", code: "internal", message: "x", elapsedS: null }, "Design failed"],
    ["not_started", { ...base, kind: "failed", code: "not_started", message: "x", elapsedS: null }, "Design not started"],
    ["interrupted", { ...base, kind: "failed", code: "interrupted", message: "x", elapsedS: null }, "Design interrupted"],
    ["lost", { ...base, kind: "lost", message: "x" }, "Lost track of this run"],
  ];
  test.each(cases)("%s", (_name, outcome, heading) => {
    expect(endedHeading(outcome)).toBe(heading);
  });
});
