/** The Shell's moments end to end: designing, ended, Back, New design, Watch, Running now and auto-resume. */
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test, vi } from "vitest";

import type { ActiveJob } from "../api/types";
import { CONNECTING_TEXT } from "../progress/DesigningView";
import { BACK_TO_SHEET } from "../progress/RunEnded";
import { fakeFetch, type FakeCall, type FakeRoute } from "../test/fakeFetch";
import { ControlledSse } from "../test/fakeStream";
import { META_DOCKER, META_HOST, parseResponse, RAW_JOB_EVENTS, REFERENCES, SCHEMA, sseBody } from "../test/fixtures";
import {
  designingHeading, ENDURANCE, EVENTS_J1, FINISHED, finishedHeading, HISTORY, HISTORY_PATH, holdRoute, jobOnceTaken,
  JOBS_PATH,  pushEvents, renderShell, setField, sheet, sheetDesign, sheetToggle, STARTED, streaming, useShellTestSetup,
} from "../test/shellHarness";
import {
  DESIGNING_COMPOSER_REASON, DESIGNING_SHEET_REASON, ENDED_COMPOSER_REASON, ENDED_SHEET_REASON, RESUMED_SHEET_REASON,
  Shell,
} from "./Shell";

useShellTestSetup();

const SIX_HOURS = parseResponse({
  fields: { endurance_hours: 6 }, chips: [{ field: "endurance_hours", label: "Endurance", text: "6 h" }],
});

test("while designing, the composer says why it is off and the sheet is read-only", async () => {
  const { calls, user } = renderShell(META_DOCKER, { "POST /api/parse": { status: 200, json: SIX_HOURS },
    ...streaming(new ControlledSse()) });
  await user.type(screen.getByLabelText("Describe the mission"), "Six hours on station");
  await user.click(sheetDesign());
  await designingHeading();

  const box = screen.getByLabelText("Describe the mission");
  expect(box).toBeDisabled();
  expect(box).toHaveAccessibleDescription(expect.stringContaining(DESIGNING_COMPOSER_REASON));
  expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  await user.type(box, "{Enter}");
  expect(calls.some((c) => c.path === "/api/parse")).toBe(false);

  await user.click(sheetToggle());
  const endurance = screen.getByLabelText(ENDURANCE);
  expect(endurance).toBeDisabled();
  expect(within(sheet()).getByText(DESIGNING_SHEET_REASON)).toBeInTheDocument();
  await user.type(endurance, "9");
  expect(endurance).toHaveValue("2.0");
});

test("after Design, focus lands on the designing heading so the start is announced", async () => {
  const { user } = renderShell(META_HOST, streaming(new ControlledSse()));

  await user.click(sheetDesign());

  const heading = await screen.findByRole("heading", { name: "Designing" });
  expect(heading).toHaveAttribute("tabindex", "-1");
  await waitFor(() => expect(heading).toHaveFocus());
});

const FAILED_MESSAGE = "The design failed unexpectedly; details are in the server log.";
const COASTAL_J1: ActiveJob = { job_id: "j1", state: "running", run_id: null, mission_name: "Coastal patrol" };
const COASTAL_J9: ActiveJob = { job_id: "j9", state: "running", run_id: null, mission_name: "Coastal patrol" };
const RIDGE_J2: ActiveJob = { job_id: "j2", state: "running", run_id: null, mission_name: "Ridge survey" };
const callsTo = (calls: FakeCall[], path: string): FakeCall[] => calls.filter((c) => c.path === path);

test("design streams its steps and lands on Design finished", async () => {
  const sse = new ControlledSse();
  const { calls, user } = renderShell(META_DOCKER, streaming(sse));
  await user.click(sheetDesign());

  const heading = await designingHeading();
  await waitFor(() => expect(heading).toHaveFocus());
  await pushEvents(sse, 0, 2);
  expect(screen.getAllByText(/^Step 1 of 6: sizing the aircraft/).length).toBeGreaterThan(0);
  await pushEvents(sse, 3, 6);
  expect(screen.getAllByText(/^Step 2 of 6: picking parts/).length).toBeGreaterThan(0);
  await pushEvents(sse, 7, 20);

  expect(await finishedHeading()).toHaveFocus();
  expect(callsTo(calls, HISTORY_PATH)).toHaveLength(2); // mount, outcome
  expect(callsTo(calls, JOBS_PATH)).toHaveLength(3); // mount, start, outcome
  // On the results the describe box is not rendered; the dock's chat box is the only composer.
  expect(screen.queryByLabelText("Describe the mission")).toBeNull();
  expect(screen.getByRole("textbox", { name: "Ask about this design" })).toBeInTheDocument();
});

test("a run that fails mid-way lands on Design failed with Back to the mission sheet", async () => {
  const failure = { seq: 6, kind: "error", data: { error: "internal", message: FAILED_MESSAGE, elapsed_s: 3.5 } };
  const { user } = renderShell(META_DOCKER, { ...STARTED,
    [`GET ${EVENTS_J1}`]: { status: 200, sse: sseBody([...RAW_JOB_EVENTS.slice(0, 6), failure]) } });
  await setField(user, ENDURANCE, "9");
  await user.click(sheetDesign());

  expect(await screen.findByRole("heading", { name: "Design failed" })).toBeInTheDocument();
  expect(screen.getByText(FAILED_MESSAGE)).toBeInTheDocument();
  // Only the results screen drops the describe box; an ended panel keeps it, off, saying why.
  expect(screen.getByLabelText("Describe the mission")).toHaveAccessibleDescription(
    expect.stringContaining(ENDED_COMPOSER_REASON));
  await user.click(screen.getByRole("button", { name: BACK_TO_SHEET }));

  expect(sheetToggle()).toHaveAttribute("aria-expanded", "true");
  const endurance = screen.getByLabelText(ENDURANCE);
  expect(endurance).toBeEnabled();
  expect(endurance).toHaveValue("9.0");
  expect(screen.getByText("Draft")).toBeInTheDocument();
});

test("the describe box is gone and the sheet locked until Back to the mission sheet", async () => {
  const { user } = renderShell(META_DOCKER, STARTED);
  await user.click(sheetDesign());
  await finishedHeading();

  expect(screen.queryByLabelText("Describe the mission")).toBeNull();
  await user.click(sheetToggle());
  expect(within(sheet()).getByText(ENDED_SHEET_REASON)).toBeInTheDocument();
  expect(screen.getByLabelText(ENDURANCE)).toBeDisabled();
  expect(screen.queryByText("Draft")).not.toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: BACK_TO_SHEET }));

  expect(screen.getByLabelText("Describe the mission")).toBeEnabled();
  expect(screen.getByLabelText(ENDURANCE)).toBeEnabled();
  expect(within(sheet()).queryByText(ENDED_SHEET_REASON)).not.toBeInTheDocument();
  expect(screen.getByText("Draft")).toBeInTheDocument();
});

test("Back to the mission sheet puts focus on the sheet's first field, never on body", async () => {
  const { user } = renderShell(META_DOCKER, STARTED);
  await user.click(sheetDesign());
  await finishedHeading();
  expect(sheetToggle()).toHaveAttribute("aria-expanded", "false");

  await user.click(screen.getByRole("button", { name: BACK_TO_SHEET }));

  await waitFor(() => expect(screen.getByLabelText("Mission name")).toHaveFocus());
  expect(document.activeElement).not.toBe(document.body);
});

test("while an outcome is shown the draft is never current; the ended job's row is, while it is listed", async () => {
  let jobsCalls = 0;
  // Mount: none. The start's refresh: j1. The outcome's refresh (and any later): none.
  const { user } = renderShell(META_HOST, { ...STARTED,
    [`GET ${JOBS_PATH}`]: () => ({ status: 200, json: { jobs: ++jobsCalls === 2 ? [COASTAL_J1] : [] } }) });
  await user.click(sheetDesign());
  await finishedHeading();

  await waitFor(() => expect(screen.queryByText("Coastal patrol · Running")).not.toBeInTheDocument());
  expect(document.querySelectorAll('[aria-current="true"]')).toHaveLength(0);
  await user.click(screen.getByRole("button", { name: BACK_TO_SHEET }));
  const draft = within(screen.getByRole("list", { name: "Designs" })).getByRole("listitem");
  expect(draft).toHaveAttribute("aria-current", "true");
});

test("New design while a run streams stops watching and lists it under Running now", async () => {
  const streams = [new ControlledSse(), new ControlledSse()];
  let opened = 0;
  let jobs: ActiveJob[] = [];
  const { calls, user } = renderShell(META_HOST, { ...STARTED,
    [`GET ${JOBS_PATH}`]: () => ({ status: 200, json: { jobs } }),
    [`GET ${EVENTS_J1}`]: () => ({ response: () => streams[opened++]!.response() }) });
  await user.click(sheetDesign());
  await designingHeading();
  await pushEvents(streams[0]!, 0, 2);
  jobs = [COASTAL_J1];

  await user.click(screen.getByRole("button", { name: "New design" }));

  await waitFor(() => expect(streams[0]!.cancelled).toBe(true));
  expect(screen.queryByRole("heading", { name: "Designing" })).not.toBeInTheDocument();
  await user.click(await screen.findByRole("button", { name: "Watch Coastal patrol (running)" }));
  expect(await designingHeading()).toBeInTheDocument();
  expect(callsTo(calls, EVENTS_J1)).toHaveLength(2);
  // Watch moves focus to the watched row: the heading does not take it back.
  expect(screen.getByText("Coastal patrol · Running")).toHaveFocus();
});

test("a watched run that ends takes focus to its outcome, even as its rail row goes", async () => {
  const sse = new ControlledSse();
  let jobs: ActiveJob[] = [COASTAL_J9];
  fakeFetch({ ...HISTORY, [`GET ${JOBS_PATH}`]: () => ({ status: 200, json: { jobs } }),
    "GET /api/jobs/j9/events": { response: () => sse.response() } });
  const release = holdRoute(JOBS_PATH);
  const user = userEvent.setup();
  render(<Shell meta={META_HOST} schema={SCHEMA} references={REFERENCES} />);
  await setField(user, ENDURANCE, "9"); // touched: no auto-resume, the user chooses Watch
  await act(async () => {
    release();
  });
  await user.click(await screen.findByRole("button", { name: "Watch Coastal patrol (running)" }));
  await designingHeading();
  expect(screen.getByText("Coastal patrol · Running")).toHaveFocus();
  jobs = [];

  await pushEvents(sse, 0, 20);

  const ended = await finishedHeading();
  await waitFor(() => expect(screen.queryByText("Coastal patrol · Running")).not.toBeInTheDocument());
  expect(ended).toHaveFocus();
});

test("watching another job while designing starts it fresh: j1's events never reach j2", async () => {
  const first = new ControlledSse();
  const second = new ControlledSse();
  let jobs: ActiveJob[] = [];
  const { calls, user } = renderShell(META_HOST, { ...streaming(first),
    [`GET ${JOBS_PATH}`]: () => ({ status: 200, json: { jobs } }),
    "GET /api/jobs/j2/events": { response: () => second.response() } });
  await waitFor(() => expect(callsTo(calls, JOBS_PATH)).toHaveLength(1));
  jobs = [COASTAL_J1, RIDGE_J2];
  await user.click(sheetDesign());
  await designingHeading();
  await pushEvents(first, 0, 2);
  expect(screen.getAllByText(/^Step 1 of 6/).length).toBeGreaterThan(0);

  await user.click(await screen.findByRole("button", { name: "Watch Ridge survey (running)" }));

  await waitFor(() => expect(first.cancelled).toBe(true));
  expect(await screen.findByText(CONNECTING_TEXT)).toBeInTheDocument();
  expect(screen.queryAllByText(/^Step 1 of 6/)).toHaveLength(0);
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Ridge survey");
  expect(screen.getByText("Ridge survey · Running")).toHaveFocus();
  await pushEvents(first, 3, 10);
  await pushEvents(second, 0, 1);
  expect(screen.queryAllByText(/^Step \d of 6/)).toHaveLength(0);
  await pushEvents(second, 2, 2);
  expect(screen.getAllByText(/^Step 1 of 6/).length).toBeGreaterThan(0);
});

test("a reload during a run reconnects to it", async () => {
  const sse = new ControlledSse();
  const { calls } = renderShell(META_HOST, {
    [`GET ${JOBS_PATH}`]: { status: 200, json: { jobs: [COASTAL_J9] } },
    "GET /api/jobs/j9/events": { response: () => sse.response() },
  });

  const heading = await designingHeading();
  expect(calls.some((c) => c.method === "POST")).toBe(false);
  expect(screen.getByText(RESUMED_SHEET_REASON)).toBeInTheDocument();
  expect(sheetToggle()).toHaveAttribute("aria-expanded", "false");
  await waitFor(() => expect(heading).toHaveFocus());
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Coastal patrol");

  await pushEvents(sse, 0, 20);

  // The ended moment keeps the run's name, not the draft's.
  expect(await finishedHeading()).toBeInTheDocument();
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Coastal patrol");
});

test("auto-resume prefers the running job over a queued one", async () => {
  const queued: ActiveJob = { ...RIDGE_J2, state: "queued" };
  const { calls } = renderShell(META_HOST, {
    [`GET ${JOBS_PATH}`]: { status: 200, json: { jobs: [queued, COASTAL_J9] } },
    "GET /api/jobs/j9/events": { response: () => new ControlledSse().response() },
  });

  await designingHeading();
  expect(calls.some((c) => c.path === "/api/jobs/j2/events")).toBe(false);
  expect(callsTo(calls, "/api/jobs/j9/events")).toHaveLength(1);
});

test("a touched draft is not replaced by auto-resume", async () => {
  const { calls } = fakeFetch({ ...HISTORY, [`GET ${JOBS_PATH}`]: { status: 200, json: { jobs: [COASTAL_J9] } } });
  const release = holdRoute(JOBS_PATH);
  const user = userEvent.setup();
  render(<Shell meta={META_HOST} schema={SCHEMA} references={REFERENCES} />);
  await setField(user, ENDURANCE, "9");

  await act(async () => {
    release();
  });

  expect(await screen.findByRole("button", { name: "Watch Coastal patrol (running)" })).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Designing" })).not.toBeInTheDocument();
  expect(calls.some((c) => c.path.endsWith("/events"))).toBe(false);
  expect(screen.getByLabelText(ENDURANCE)).toHaveValue("9.0");
});

test("an assumptions-only edit counts as touched: auto-resume leaves the draft alone", async () => {
  const { calls } = fakeFetch({ ...HISTORY, [`GET ${JOBS_PATH}`]: { status: 200, json: { jobs: [COASTAL_J9] } } });
  const release = holdRoute(JOBS_PATH);
  const user = userEvent.setup();
  render(<Shell meta={META_HOST} schema={SCHEMA} references={REFERENCES} />);
  const field = SCHEMA.assumptions.groups[0]!.fields[0]!;
  await user.click(screen.getByText("Design assumptions", { exact: false }));
  await setField(user, field.label, String(field.default + 1));

  await act(async () => {
    release();
  });

  expect(await screen.findByRole("button", { name: "Watch Coastal patrol (running)" })).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Designing" })).not.toBeInTheDocument();
  expect(calls.some((c) => c.path.endsWith("/events"))).toBe(false);
});

test("a start cut off by New design still shows under Running now once the server has it", async () => {
  const { routes, watch } = jobOnceTaken("/api/runs");
  const { calls, user } = renderShell(META_HOST, { ...STARTED, ...routes });
  await waitFor(() => expect(callsTo(calls, JOBS_PATH)).toHaveLength(1));
  const release = holdRoute("/api/runs");
  await user.click(sheetDesign());

  await user.click(screen.getByRole("button", { name: "New design" }));
  expect(sheetDesign()).not.toHaveAttribute("aria-disabled"); // the next design does not wait for it
  await act(async () => {
    release();
  });

  await waitFor(() => expect(watch()).toBeInTheDocument());
  expect(screen.queryByRole("heading", { name: "Designing" })).not.toBeInTheDocument();
});

test("a start cut off by Watch still shows under Running now once the server has it", async () => {
  let jobs: ActiveJob[] = [RIDGE_J2];
  const accept = (): FakeRoute => {
    jobs = [RIDGE_J2, COASTAL_J1]; // listed once the server has taken the start, not before
    return { status: 202, json: { job_id: "j1", clarification: null } };
  };
  fakeFetch({ ...HISTORY, ...STARTED, "POST /api/runs": accept,
    [`GET ${JOBS_PATH}`]: () => ({ status: 200, json: { jobs } }),
    "GET /api/jobs/j2/events": { response: () => new ControlledSse().response() } });
  const releaseJobs = holdRoute(JOBS_PATH);
  const user = userEvent.setup();
  render(<Shell meta={META_HOST} schema={SCHEMA} references={REFERENCES} />);
  await setField(user, ENDURANCE, "9"); // touched before the jobs answer is read: no auto-resume
  await act(async () => {
    releaseJobs();
  });
  const release = holdRoute("/api/runs");
  await user.click(sheetDesign());

  await user.click(await screen.findByRole("button", { name: "Watch Ridge survey (running)" }));
  await act(async () => {
    release();
  });

  expect(await screen.findByRole("button", { name: "Watch Coastal patrol (running)" })).toBeInTheDocument();
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Ridge survey");
});

test("auto-resume never replaces a design that is starting", async () => {
  const { calls } = fakeFetch({ ...HISTORY, ...streaming(new ControlledSse()),
    [`GET ${JOBS_PATH}`]: { status: 200, json: { jobs: [COASTAL_J9] } } });
  const releaseJobs = holdRoute(JOBS_PATH);
  const releaseStart = holdRoute("/api/runs");
  const user = userEvent.setup();
  render(<Shell meta={META_HOST} schema={SCHEMA} references={REFERENCES} />);
  await user.click(sheetDesign());

  await act(async () => {
    releaseJobs();
  });
  await act(async () => {
    releaseStart();
  });

  await designingHeading();
  expect(calls.find((c) => c.method === "POST")!.init.signal?.aborted).not.toBe(true);
  expect(callsTo(calls, EVENTS_J1)).toHaveLength(1);
  expect(calls.some((c) => c.path === "/api/jobs/j9/events")).toBe(false);
});

test("a late event after New design changes nothing", async () => {
  const sse = new ControlledSse();
  const { user } = renderShell(META_HOST, streaming(sse));
  await user.click(sheetDesign());
  await designingHeading();
  await user.click(screen.getByRole("button", { name: "New design" }));
  await waitFor(() => expect(sse.cancelled).toBe(true));

  await pushEvents(sse, 0, 20);

  expect(screen.queryByRole("heading", { name: "Designing" })).not.toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: FINISHED })).not.toBeInTheDocument();
  expect(screen.getByText("Draft")).toBeInTheDocument();
  expect(screen.getByLabelText(ENDURANCE)).toBeEnabled();
});

test("returning to the tab refreshes running designs and history", async () => {
  const { calls } = renderShell(META_HOST, {});
  await waitFor(() => expect(callsTo(calls, JOBS_PATH)).toHaveLength(1));
  const visibility = vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
  act(() => {
    document.dispatchEvent(new Event("visibilitychange"));
  });
  expect(callsTo(calls, JOBS_PATH)).toHaveLength(1);

  visibility.mockReturnValue("visible");
  act(() => {
    document.dispatchEvent(new Event("visibilitychange"));
  });

  await waitFor(() => expect(callsTo(calls, JOBS_PATH)).toHaveLength(2));
  expect(callsTo(calls, HISTORY_PATH)).toHaveLength(2);
  visibility.mockRestore();
});

test("a failed load of running designs says so in the rail", async () => {
  renderShell(META_HOST, { [`GET ${JOBS_PATH}`]: { status: 200, text: "<html>" } });

  expect(await within(screen.getByRole("navigation")).findByText("Couldn't refresh running designs.")).toBeInTheDocument();
});
