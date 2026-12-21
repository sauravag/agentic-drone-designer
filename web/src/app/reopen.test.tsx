/** Opening an earlier run from the rail, and the run's own chat in the results dock however the run was reached. */
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";

import type { ActiveJob, RunListItem } from "../api/types";
import { BACK_TO_SHEET } from "../progress/RunEnded";
import { CHAT_BOX_LABEL } from "../results/chatCopy";
import { INTERRUPTED_MESSAGE } from "../run/runOutcome";
import { fakeFetch } from "../test/fakeFetch";
import { ControlledSse } from "../test/fakeStream";
import { META_DOCKER, META_HOST, RAW_RUN_DETAIL, REFERENCES, RUN_PAGE, SCHEMA } from "../test/fixtures";
import {
  COAST_ID, COAST_RESULTS, designingHeading, ENDURANCE, FINISHED, finishedHeading, HISTORY, HISTORY_PATH, holdRoute,
  JOBS_PATH, pushEvents, renderShell, setField, sheetDesign, streaming, useShellTestSetup,
} from "../test/shellHarness";
import { Shell } from "./Shell";

useShellTestSetup();

const COASTAL_J9: ActiveJob = { job_id: "j9", state: "running", run_id: null, mission_name: "Coastal patrol" };
const COASTAL_J1: ActiveJob = { job_id: "j1", state: "running", run_id: null, mission_name: "Coastal patrol" };
/** The fixture chat's first message, as saved in the run folder. */
const SAVED_QUESTION = "A 2 h patrol drone";
const LINEAGE = (RAW_RUN_DETAIL.lineage as { text: string }).text;

const coastButton = (): HTMLElement => screen.getByRole("button", { name: /Coast watch/ });
const dock = (): HTMLElement => screen.getByRole("complementary", { name: "Design chat" });

function interrupted(runId: string, name: string): RunListItem {
  return { ...RUN_PAGE.items[0]!, run_id: runId, mission_name: name, status: "interrupted", status_label: "Interrupted" };
}

test("an earlier run opens on its results, its row current, the heading spoken not focused", async () => {
  const { user } = renderShell(META_HOST, COAST_RESULTS);
  await user.click(await screen.findByRole("button", { name: /Coast watch/ }));

  const heading = await finishedHeading();
  expect(heading).not.toHaveFocus();
  expect(coastButton()).toHaveFocus();
  expect(coastButton()).toHaveAttribute("aria-current", "true");
  expect(await screen.findByText(`${FINISHED}.`)).toBeInTheDocument(); // the status region, once
  expect(screen.getAllByText(`${FINISHED}.`)).toHaveLength(1);
});

test("an opened run's dock shows its saved chat and asks about this design", async () => {
  const { user } = renderShell(META_DOCKER, COAST_RESULTS);
  await user.click(await screen.findByRole("button", { name: /Coast watch/ }));
  await finishedHeading();

  expect(await within(dock()).findByText(SAVED_QUESTION)).toBeInTheDocument();
  expect(within(dock()).getByRole("textbox", { name: CHAT_BOX_LABEL })).toBeEnabled();
  expect(screen.queryByRole("textbox", { name: "Describe the mission" })).toBeNull();
  expect(screen.getAllByRole("textbox", { name: /about this design|describe the mission/i })).toHaveLength(1);
});

test("the lineage line shows under the heading", async () => {
  const { user } = renderShell(META_HOST, COAST_RESULTS);
  await user.click(await screen.findByRole("button", { name: /Coast watch/ }));
  const heading = await finishedHeading();

  const line = await screen.findByText(LINEAGE);
  expect(line).toHaveClass("results-lineage");
  expect(heading.compareDocumentPosition(line) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
});

test("an interrupted run opens with honest words and Back", async () => {
  const cut = interrupted("20261218T060000Z-cut", "Cut short");
  const { user } = renderShell(META_HOST, {
    [`GET ${HISTORY_PATH}`]: { status: 200, json: { ...RUN_PAGE, items: [cut, ...RUN_PAGE.items] } },
  });
  await user.click(await screen.findByRole("button", { name: /Cut short/ }));

  expect(await screen.findByRole("heading", { level: 2, name: "Design interrupted" })).not.toHaveFocus();
  expect(screen.getByText(INTERRUPTED_MESSAGE)).toBeInTheDocument();
  expect(screen.queryByRole("tablist", { name: "Results" })).toBeNull();
  await user.click(screen.getByRole("button", { name: BACK_TO_SHEET }));
  await waitFor(() => expect(screen.getByLabelText("Mission name")).toHaveFocus());
});

test("opening a second interrupted run right after another says it again", async () => {
  const first = interrupted("20261218T060000Z-cut", "Cut short");
  const second = interrupted("20261218T050000Z-cut2", "Cut again");
  const { user } = renderShell(META_HOST, {
    [`GET ${HISTORY_PATH}`]: { status: 200, json: { ...RUN_PAGE, items: [first, second, ...RUN_PAGE.items] } },
  });
  const endedStatus = (): HTMLElement =>
    within(screen.getByRole("heading", { level: 2, name: "Design interrupted" }).closest("section")!).getByRole("status");

  await user.click(await screen.findByRole("button", { name: /Cut short/ }));
  await waitFor(() => expect(endedStatus()).toHaveTextContent("Design interrupted."));
  const firstRegion = endedStatus();

  await user.click(screen.getByRole("button", { name: /Cut again/ }));

  // A fresh panel: its status region starts empty and then says the heading, which is a change a reader announces.
  await waitFor(() => expect(endedStatus()).not.toBe(firstRegion));
  await waitFor(() => expect(endedStatus()).toHaveTextContent("Design interrupted."));
  expect(screen.getByText("20261218T050000Z-cut2")).toBeInTheDocument();
});

test("a watched run ends with its own chat in the dock", async () => {
  const sse = new ControlledSse();
  let jobs: ActiveJob[] = [COASTAL_J9];
  fakeFetch({ ...HISTORY, [`GET ${JOBS_PATH}`]: () => ({ status: 200, json: { jobs } }),
    "GET /api/jobs/j9/events": { response: () => sse.response() } });
  const release = holdRoute(JOBS_PATH);
  const user = userEvent.setup();
  render(<Shell meta={META_DOCKER} schema={SCHEMA} references={REFERENCES} />);
  await setField(user, ENDURANCE, "9"); // touched: no auto-resume, the user chooses Watch
  await act(async () => {
    release();
  });
  await user.click(await screen.findByRole("button", { name: "Watch Coastal patrol (running)" }));
  await designingHeading();
  jobs = [];

  await pushEvents(sse, 0, 20);

  await finishedHeading();
  expect(await within(dock()).findByText(SAVED_QUESTION)).toBeInTheDocument();
  expect(within(dock()).getByRole("textbox", { name: CHAT_BOX_LABEL })).toBeInTheDocument();
});

test("a run resumed after a reload ends with its own chat in the dock", async () => {
  const sse = new ControlledSse();
  renderShell(META_DOCKER, {
    [`GET ${JOBS_PATH}`]: { status: 200, json: { jobs: [COASTAL_J9] } },
    "GET /api/jobs/j9/events": { response: () => sse.response() },
  });
  await designingHeading();

  await pushEvents(sse, 0, 20);

  await finishedHeading();
  expect(await within(dock()).findByText(SAVED_QUESTION)).toBeInTheDocument();
});

test("opening a run while one streams stops watching it", async () => {
  const sse = new ControlledSse();
  let jobs: ActiveJob[] = [];
  const { user } = renderShell(META_HOST, { ...streaming(sse), ...COAST_RESULTS,
    [`GET ${JOBS_PATH}`]: () => ({ status: 200, json: { jobs } }) });
  await user.click(sheetDesign());
  await designingHeading();
  await pushEvents(sse, 0, 2);
  jobs = [COASTAL_J1];

  await user.click(coastButton());

  await waitFor(() => expect(sse.cancelled).toBe(true));
  expect(await finishedHeading()).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Designing" })).toBeNull();
  await user.click(screen.getByRole("button", { name: "New design" }));
  expect(await screen.findByRole("button", { name: "Watch Coastal patrol (running)" })).toBeInTheDocument();
});

test("Back from an opened run returns to the draft untouched", async () => {
  const { user } = renderShell(META_HOST, COAST_RESULTS);
  await setField(user, ENDURANCE, "9");
  await user.click(coastButton());
  await finishedHeading();
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Coast watch");

  await user.click(screen.getByRole("button", { name: BACK_TO_SHEET }));

  expect(screen.getByLabelText(ENDURANCE)).toHaveValue("9.0");
  expect(screen.getByLabelText(ENDURANCE)).toBeEnabled();
  expect(screen.getByText("Draft")).toBeInTheDocument();
  expect(screen.getByRole("textbox", { name: "Describe the mission" })).toBeInTheDocument();
  expect(coastButton()).not.toHaveAttribute("aria-current");
  expect(screen.queryByRole("complementary", { name: "Design chat" })).toBeNull();
});

test("the coast route answers with the coast run's own id", () => {
  const route = COAST_RESULTS[`GET /api/runs/${COAST_ID}`] as { json: { run_id: string } };
  expect(route.json.run_id).toBe(COAST_ID);
});
