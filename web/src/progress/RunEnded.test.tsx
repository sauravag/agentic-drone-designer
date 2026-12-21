import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { toStreamItem } from "../api/jobEventGuards";
import type { JobEvent } from "../api/types";
import { JOB_EVENTS } from "../test/fixtures";
import { initProgress, progressReducer, type ProgressState } from "./progressState";
import * as runEndedModule from "./RunEnded";
import { BACK_TO_SHEET, RunEnded } from "./RunEnded";
import type { EndedRun, ShownRun } from "./RunScreen";

const RUN_ID = "20261219T101500Z-g1-demo";
const PENDING_TEXT = "Results open here in the next update.";
const NOT_STARTED_HINT = "Needs the Docker image: docker compose up ui";
const HOSTILE = "<img src=x onerror=alert(1)>";

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
});

/** A raw server event read through the real guard, as the app would see it. */
function jobEvent(seq: number, kind: string, data: unknown): JobEvent {
  const item = toStreamItem({ id: String(seq), event: kind, data: JSON.stringify(data) });
  if (item === null || item.kind === "clock") throw new Error(`event ${seq} did not read`);
  return item;
}

const replay = (events: JobEvent[]): ProgressState =>
  events.reduce((s, event) => progressReducer(s, { type: "event", event, at: 0 }), initProgress("j1"));

function endedFrom(progress: ProgressState, shouldTakeFocus = true): EndedRun {
  if (progress.outcome === null) throw new Error("the progress has not ended");
  return { outcome: progress.outcome, progress, shouldTakeFocus };
}

const FINISHED = replay(JOB_EVENTS);

function show(ended: ShownRun, onBackToSheet = vi.fn()) {
  const view = render(<RunEnded ended={ended} onBackToSheet={onBackToSheet} />);
  return { ...view, onBackToSheet };
}

test("the copy holds the values the plan fixes, and the pending line is gone", () => {
  expect(BACK_TO_SHEET).toBe("Back to the mission sheet");
  expect("RESULTS_PENDING_TEXT" in runEndedModule).toBe(false);
});

test("a finished outcome given to RunEnded shows its run id and no pending text", () => {
  const { onBackToSheet } = show(endedFrom(FINISHED));
  const section = screen.getByRole("region", { name: "Design finished: Works" });
  expect(within(section).getByRole("heading", { level: 2 })).toHaveFocus();
  expect(within(section).queryByText(PENDING_TEXT)).toBeNull();
  expect(within(section).getByText(RUN_ID).tagName).toBe("CODE");
  expect(within(section).getByRole("list", { name: "Steps" })).toBeInTheDocument();
  fireEvent.click(within(section).getByRole("button", { name: BACK_TO_SHEET }));
  expect(onBackToSheet).toHaveBeenCalledTimes(1);
});

test("a finished run's own message is shown", () => {
  const done = jobEvent(20, "done", {
    run_id: RUN_ID,
    status: "not_converged",
    status_label: "Does not close",
    message: "Nine tries.",
    elapsed_s: 9,
  });
  show(endedFrom(replay([...JOB_EVENTS.slice(0, 20), done])));
  expect(screen.getByRole("heading", { name: "Design finished: Does not close" })).toBeInTheDocument();
  expect(screen.getByText("Nine tries.")).toBeInTheDocument();
});

test("the ended heading takes focus only when focus was in the run view", () => {
  render(<button type="button">Rail run</button>);
  const rail = screen.getByRole("button", { name: "Rail run" });
  rail.focus();
  show(endedFrom(FINISHED, false));
  expect(rail).toHaveFocus();
});

test("a not_started error reads Design not started with the server's hint", () => {
  const error = jobEvent(0, "error", { error: "not_started", message: NOT_STARTED_HINT });
  const { container } = show(endedFrom(replay([error])));
  expect(screen.getByRole("heading", { level: 2, name: "Design not started" })).toBeInTheDocument();
  expect(screen.getByText(NOT_STARTED_HINT)).toBeInTheDocument();
  expect(screen.queryByText(PENDING_TEXT)).toBeNull();
  expect(container.querySelector("code")).toBeNull();
});

test("a failure after the first stage shows the run id the stages named", () => {
  const error = jobEvent(7, "error", { error: "internal", message: "It broke." });
  show(endedFrom(replay([...JOB_EVENTS.slice(0, 7), error])));
  expect(screen.getByRole("heading", { level: 2, name: "Design failed" })).toBeInTheDocument();
  expect(screen.getByText("It broke.")).toBeInTheDocument();
  expect(screen.getByText(RUN_ID).tagName).toBe("CODE");
  expect(screen.queryByText(PENDING_TEXT)).toBeNull();
});

test("a failed run's step list says where it stopped, in words, and never in progress", () => {
  const error = jobEvent(7, "error", { error: "internal", message: "It broke." });
  show(endedFrom(replay([...JOB_EVENTS.slice(0, 7), error])));
  const items = within(screen.getByRole("list", { name: "Steps" })).getAllByRole("listitem");
  expect(items[0]).toHaveTextContent("done");
  expect(items[1]).toHaveTextContent(/picking parts\s*■\s*stopped/);
  expect(items[1]).not.toHaveAttribute("aria-current");
  expect(items[2]).toHaveTextContent("to do");
  expect(screen.queryByText("in progress")).toBeNull();
});

test("a lost run shows its message and the run id when known", () => {
  const progress = progressReducer(replay(JOB_EVENTS.slice(0, 7)), {
    type: "outcome",
    outcome: { kind: "lost", jobId: "j1", runId: RUN_ID, message: "No such job." },
  });
  show(endedFrom(progress));
  expect(screen.getByRole("heading", { level: 2, name: "Lost track of this run" })).toBeInTheDocument();
  expect(screen.getByText("No such job.")).toBeInTheDocument();
  expect(screen.getByText(RUN_ID).tagName).toBe("CODE");
});

test("when the panel takes focus the heading is read, so its status region stays empty", () => {
  show(endedFrom(FINISHED, true));
  expect(screen.getByRole("heading", { level: 2, name: "Design finished: Works" })).toHaveFocus();
  const regions = screen.getAllByRole("status");
  expect(regions).toHaveLength(1);
  expect(regions[0]).toBeEmptyDOMElement();
});

test("its own status region announces the outcome when the panel does not take focus", () => {
  show(endedFrom(FINISHED, false));
  const regions = screen.getAllByRole("status");
  expect(regions).toHaveLength(1);
  expect(regions[0]).toHaveTextContent("Design finished: Works.");
});

test("hostile text in a message renders literally", () => {
  const { container } = show(endedFrom(replay([jobEvent(0, "error", { error: "internal", message: HOSTILE })])));
  expect(container.querySelector("img")).toBeNull();
  expect(screen.getByText(HOSTILE)).toBeInTheDocument();
});

test("a run that needs more information says so with the agent's question", () => {
  const done = jobEvent(20, "done", { run_id: RUN_ID, status: "clarification", message: "What payload?", elapsed_s: 3 });
  const { container } = show(endedFrom(replay([...JOB_EVENTS.slice(0, 20), done])));
  expect(screen.getByRole("heading", { level: 2, name: "The design needs more information" })).toBeInTheDocument();
  expect(screen.getByText("What payload?")).toBeInTheDocument();
  expect(screen.queryByText(PENDING_TEXT)).toBeNull();
  expect(container.querySelectorAll("code")).toHaveLength(1);
});

test("a question shows its run id", () => {
  const done = jobEvent(20, "done", { run_id: RUN_ID, status: "clarification", message: "What payload?", elapsed_s: 3 });
  show(endedFrom(replay([...JOB_EVENTS.slice(0, 20), done])));
  const section = screen.getByRole("region", { name: "The design needs more information" });
  expect(within(section).getByText(RUN_ID).tagName).toBe("CODE");
});

test("an opened run's panel has no steps to unfold", () => {
  const opened: ShownRun = {
    outcome: { kind: "failed", jobId: null, runId: RUN_ID, code: "interrupted", message: "Stopped.", elapsedS: null },
    progress: null,
    shouldTakeFocus: false,
  };
  const { container } = show(opened);
  expect(screen.getByRole("heading", { level: 2, name: "Design interrupted" })).toBeInTheDocument();
  expect(screen.getByText(RUN_ID).tagName).toBe("CODE");
  expect(screen.queryByRole("list", { name: "Steps" })).toBeNull();
  expect(container.querySelector("details")).toBeNull();
});
