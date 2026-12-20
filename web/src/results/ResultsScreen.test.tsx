import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";

import { initProgress, progressReducer, type ProgressState } from "../progress/progressState";
import { BACK_TO_SHEET } from "../progress/RunEnded";
import type { EndedRun } from "../progress/RunScreen";
import { fakeFetch, type FakeRoute } from "../test/fakeFetch";
import { JOB_EVENTS, RAW_RUN_DETAIL, RUN_DETAIL } from "../test/fixtures";
import { ARCHIVE_LABEL } from "./download";
import {
  designedInText, RESULTS_FAILED_PREFIX, RESULTS_LOADING_TEXT, RESULTS_STILL_WRITING_TEXT, TRY_AGAIN,
} from "./resultsCopy";
import { ResultsScreen } from "./ResultsScreen";

const RUN_ID = "20261219T101500Z-g1-demo";
const ROUTE = `GET /api/runs/${RUN_ID}`;
const HEADING = "Design finished: Works";

vi.mock("./LazyAircraftView", () => ({
  LazyAircraftView: ({ onOpenFiles }: { onOpenFiles: () => void }) => (
    <button type="button" onClick={onOpenFiles}>Open the Files tab</button>
  ),
}));

afterEach(() => {
  vi.unstubAllGlobals();
});

const PROGRESS: ProgressState = JOB_EVENTS.reduce(
  (s, event) => progressReducer(s, { type: "event", event, at: 0 }), initProgress("j1"));

function ended(shouldTakeFocus = true, elapsedS: number | null = 754): EndedRun {
  const outcome = PROGRESS.outcome;
  if (outcome?.kind !== "finished") throw new Error("the fixture run did not finish");
  return { outcome: { ...outcome, elapsedS }, progress: PROGRESS, shouldTakeFocus };
}

function show(route: FakeRoute = { status: 200, json: RAW_RUN_DETAIL }, run = ended()) {
  const { calls } = fakeFetch({ [ROUTE]: route });
  const onBackToSheet = vi.fn();
  const user = userEvent.setup();
  render(<ResultsScreen ended={run} missionName="Demo" thread={<p>The thread</p>} onBackToSheet={onBackToSheet} />);
  return { calls, onBackToSheet, user };
}

const statusTexts = (): string[] => screen.getAllByRole("status").map((r) => r.textContent ?? "");

test("the copy holds the values the plan fixes", () => {
  expect(RESULTS_LOADING_TEXT).toBe("Loading the results…");
  expect(RESULTS_FAILED_PREFIX).toBe("The results could not be loaded:");
  expect(RESULTS_STILL_WRITING_TEXT).toBe("The run's files are still being written. Try again in a moment.");
  expect(TRY_AGAIN).toBe("Try again");
  expect(designedInText(754)).toBe("Designed in 12:34");
});

test("the heading takes focus when the run view had it; otherwise it is spoken once", async () => {
  show();
  expect(screen.getByRole("heading", { level: 2, name: HEADING })).toHaveFocus();
  expect(await screen.findByRole("tab", { name: "Overview" })).toHaveAttribute("aria-selected", "true");
  expect(statusTexts().join("")).not.toContain(HEADING);
});

test("without focus the outcome is spoken once by its own region", async () => {
  render(<button type="button">Rail run</button>);
  const rail = screen.getByRole("button", { name: "Rail run" });
  rail.focus();
  show(undefined, ended(false));
  expect(rail).toHaveFocus();
  expect(statusTexts().filter((t) => t === `${HEADING}.`)).toHaveLength(1);
  await screen.findByRole("tab", { name: "Overview" });
});

test("the header holds only the heading, Download all and Back; the verdict sentence is said once", async () => {
  const { onBackToSheet, user } = show();
  await screen.findByRole("tab", { name: "Overview" });
  const sentence = RUN_DETAIL.summary?.verdict?.sentence ?? "";
  expect(sentence).not.toBe("");
  expect(screen.getAllByText(sentence)).toHaveLength(1);
  const header = screen.getByRole("heading", { level: 2 }).closest("header") as HTMLElement;
  expect(within(header).queryByText(sentence)).toBeNull();
  expect(within(header).getByRole("button", { name: ARCHIVE_LABEL })).toBeInTheDocument();
  await user.click(within(header).getByRole("button", { name: BACK_TO_SHEET }));
  expect(onBackToSheet).toHaveBeenCalledTimes(1);
});

test("loading is not announced; a failed load is, once", async () => {
  show({ status: 404, json: { error: "not_found", message: "No run with that id." } });
  expect(screen.getByText(RESULTS_LOADING_TEXT).closest("[aria-busy='true']")).not.toBeNull();
  expect(statusTexts().join("")).not.toContain(RESULTS_LOADING_TEXT);

  const failure = `${RESULTS_FAILED_PREFIX} No run with that id.`;
  expect(await screen.findByText(failure)).toBeInTheDocument();
  expect(statusTexts().filter((t) => t.includes(failure))).toHaveLength(1);
  expect(screen.getAllByText(failure)).toHaveLength(1);
  expect(screen.getByRole("button", { name: TRY_AGAIN })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: BACK_TO_SHEET })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: ARCHIVE_LABEL })).toBeNull();
});

test("Try again fetches again, keeps focus on the results and loads", async () => {
  const { calls, user } = show({ status: 500, json: { error: "internal", message: "It broke." } });
  const retry = await screen.findByRole("button", { name: TRY_AGAIN });
  const second = fakeFetch({ [ROUTE]: { status: 200, json: RAW_RUN_DETAIL } });
  await user.click(retry);
  expect(screen.getByRole("heading", { level: 2, name: HEADING })).toHaveFocus();
  expect(await screen.findByRole("tab", { name: "Overview" })).toBeInTheDocument();
  expect(calls).toHaveLength(1);
  expect(second.calls).toHaveLength(1);
});

test("a run still being written says so with Try again", async () => {
  show({ status: 200, json: { ...RAW_RUN_DETAIL, status: "running" } });
  expect(await screen.findByText(RESULTS_STILL_WRITING_TEXT)).toBeInTheDocument();
  expect(statusTexts().filter((t) => t.includes(RESULTS_STILL_WRITING_TEXT))).toHaveLength(1);
  expect(screen.getByRole("button", { name: TRY_AGAIN })).toBeInTheDocument();
});

test("Open the Files tab from the 3D view selects and focuses Files", async () => {
  const { user } = show();
  await user.click(await screen.findByRole("button", { name: "Open the Files tab" }));
  const files = screen.getByRole("tab", { name: "Files" });
  expect(files).toHaveAttribute("aria-selected", "true");
  await waitFor(() => expect(files).toHaveFocus());
  expect(within(screen.getByRole("tabpanel")).getByRole("button", { name: ARCHIVE_LABEL })).toBeInTheDocument();
});

test("the Report and Files tabs mount their panels", async () => {
  const { user } = show();
  await user.click(await screen.findByRole("tab", { name: "Report" }));
  expect(within(screen.getByRole("tabpanel")).getAllByRole("heading", { level: 3 }).length).toBeGreaterThan(0);
  await user.click(screen.getByRole("tab", { name: "Files" }));
  expect(within(screen.getByRole("tabpanel")).getByRole("heading", { name: "Run folder" })).toBeInTheDocument();
});

test("the dock shows the thread, Designed in 12:34 and the steps folded away", async () => {
  show();
  const dock = screen.getByRole("complementary", { name: "Design thread" });
  expect(within(dock).getByText("The thread")).toBeInTheDocument();
  expect(within(dock).getByText("Designed in 12:34")).toBeInTheDocument();
  const details = within(dock).getByText("Steps and stage cards").closest("details") as HTMLDetailsElement;
  expect(details.open).toBe(false);
  expect(within(details).getByRole("list", { name: "Steps", hidden: true })).toBeInTheDocument();
  await screen.findByRole("tab", { name: "Overview" });
});

test("no elapsed time, no Designed in line", async () => {
  show(undefined, ended(true, null));
  expect(screen.queryByText(/^Designed in/)).toBeNull();
  await screen.findByRole("tab", { name: "Overview" });
});
