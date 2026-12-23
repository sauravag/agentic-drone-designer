import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";

import { initProgress, progressReducer, type ProgressState } from "../progress/progressState";
import { BACK_TO_SHEET } from "../progress/RunEnded";
import type { EndedRun } from "../progress/RunScreen";
import { fakeFetch, type FakeRoute } from "../test/fakeFetch";
import { JOB_EVENTS, META_DOCKER, RAW_RUN_DETAIL, RUN_DETAIL } from "../test/fixtures";
import { CHAT_BOX_LABEL } from "./chatCopy";
import { ARCHIVE_LABEL } from "./download";
import { EDIT_LABEL } from "./optionsCopy";
import {
  designedInText, RESULTS_FAILED_PREFIX, RESULTS_LOADING_TEXT, RESULTS_STILL_WRITING_TEXT, TRY_AGAIN,
} from "./resultsCopy";
import { ResultsScreen } from "./ResultsScreen";

const RUN_ID = "20261219T101500Z-g1-demo";
const ROUTE = `GET /api/runs/${RUN_ID}`;
const HEADING = "Design finished: Works";
const CHAT_MAX_CHARS = 2000;
const DOCK = { name: "This run" } as const;

vi.mock("./LazyAircraftView", () => ({
  LazyAircraftView: ({ onOpenFiles }: { onOpenFiles: () => void }) => (
    <button type="button" onClick={onOpenFiles}>Open the Files tab</button>
  ),
}));

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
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
  render(<ResultsScreen run={run} missionName="Demo" llm={META_DOCKER.llm}
    chatMaxChars={CHAT_MAX_CHARS} onBackToSheet={onBackToSheet} onOpenRerun={vi.fn()} />);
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

test("the header holds the heading and its three actions; the verdict sentence is said once", async () => {
  const { onBackToSheet, user } = show();
  await screen.findByRole("tab", { name: "Overview" });
  const sentence = RUN_DETAIL.summary?.verdict?.sentence ?? "";
  expect(sentence).not.toBe("");
  expect(screen.getAllByText(sentence)).toHaveLength(1);
  const header = screen.getByRole("heading", { level: 2 }).closest("header") as HTMLElement;
  expect(within(header).queryByText(sentence)).toBeNull();
  expect(within(header).getAllByRole("button").map((button) => button.textContent)).toEqual([
    EDIT_LABEL, ARCHIVE_LABEL, BACK_TO_SHEET]);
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

test("the dock shows the run's chat, Designed in 12:34 and the steps folded away", async () => {
  show();
  const dock = screen.getByRole("complementary", DOCK);
  // The dock is not named as the chat inside it: one "Design chat" region, no landmark of the same name.
  expect(screen.queryByRole("complementary", { name: "Design chat" })).toBeNull();
  // No chat until the run has loaded; then its saved messages and the box that asks about it.
  expect(within(dock).queryByRole("textbox")).toBeNull();
  expect(await within(dock).findByText("A 2 h patrol drone")).toBeInTheDocument();
  expect(within(dock).getByRole("textbox", { name: CHAT_BOX_LABEL })).toBeEnabled();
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

const ARCHIVE_URL = `/api/runs/${RUN_ID}/archive`;
const ZIP_NAME = `${RUN_ID}.zip`;

/** The archive answers only when released, and honours its abort signal as a real fetch does. */
function holdArchive(): { release: (response: Response) => void; signal: () => AbortSignal | undefined } {
  fakeFetch({ [ROUTE]: { status: 200, json: RAW_RUN_DETAIL } });
  const routed = globalThis.fetch;
  let release: (response: Response) => void = () => undefined;
  let seen: AbortSignal | undefined;
  vi.stubGlobal("fetch", (input: string, init: RequestInit = {}) => {
    if (input !== ARCHIVE_URL) return routed(input, init);
    seen = init.signal ?? undefined;
    return new Promise<Response>((resolve, reject) => {
      release = resolve;
      seen?.addEventListener("abort", () => { reject(new DOMException("aborted", "AbortError")); });
    });
  });
  return { release: (response) => { release(response); }, signal: () => seen };
}

function spyOnSaves(): { saved: string[] } {
  const saved: string[] = [];
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:fake", revokeObjectURL: vi.fn() }));
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    saved.push(this.download);
  });
  return { saved };
}

test("a zip started on the Files tab still arrives after switching tabs, and the header shares its state", async () => {
  const held = holdArchive();
  const { saved } = spyOnSaves();
  const user = userEvent.setup();
  render(<ResultsScreen run={ended()} missionName="Demo" llm={META_DOCKER.llm}
    chatMaxChars={CHAT_MAX_CHARS} onBackToSheet={vi.fn()} onOpenRerun={vi.fn()} />);
  await user.click(await screen.findByRole("tab", { name: "Files" }));
  await user.click(within(screen.getByRole("tabpanel")).getByRole("button", { name: ARCHIVE_LABEL }));
  const header = screen.getByRole("heading", { level: 2 }).closest("header") as HTMLElement;
  expect(within(header).getByRole("button", { name: ARCHIVE_LABEL })).toHaveAttribute("aria-disabled", "true");
  await user.click(screen.getByRole("tab", { name: "Sizing" }));
  expect(held.signal()?.aborted).toBe(false);
  held.release(new Response("zip", { status: 200 }));
  await waitFor(() => expect(saved).toEqual([ZIP_NAME]));
  await waitFor(() => expect(within(header).getByRole("button", { name: ARCHIVE_LABEL })).not.toHaveAttribute("aria-disabled"));
});

test("a zip that fails after a tab switch is said once in the screen's one download status", async () => {
  const held = holdArchive();
  spyOnSaves();
  const user = userEvent.setup();
  render(<ResultsScreen run={ended()} missionName="Demo" llm={META_DOCKER.llm}
    chatMaxChars={CHAT_MAX_CHARS} onBackToSheet={vi.fn()} onOpenRerun={vi.fn()} />);
  const header = (await screen.findByRole("heading", { level: 2 })).closest("header") as HTMLElement;
  await screen.findByRole("tab", { name: "Overview" });
  await user.click(within(header).getByRole("button", { name: ARCHIVE_LABEL }));
  await user.click(screen.getByRole("tab", { name: "Report" }));
  await user.click(screen.getByRole("tab", { name: "Files" }));
  held.release(new Response(JSON.stringify({ error: "too_large", message: "Too big.", field_errors: [] }),
    { status: 413, headers: { "Content-Type": "application/json" } }));
  const message = `Could not download ${ZIP_NAME}: Too big.`;
  await waitFor(() => expect(statusTexts().filter((t) => t === message)).toHaveLength(1));
  expect(within(screen.getByRole("tabpanel")).getByText(message, { selector: ".download-failed" })).toBeInTheDocument();
});

test("leaving the results aborts a download in flight", async () => {
  const held = holdArchive();
  spyOnSaves();
  const user = userEvent.setup();
  const { unmount } = render(
    <ResultsScreen run={ended()} missionName="Demo" llm={META_DOCKER.llm}
    chatMaxChars={CHAT_MAX_CHARS} onBackToSheet={vi.fn()} onOpenRerun={vi.fn()} />);
  await screen.findByRole("tab", { name: "Overview" });
  const header = screen.getByRole("heading", { level: 2 }).closest("header") as HTMLElement;
  await user.click(within(header).getByRole("button", { name: ARCHIVE_LABEL }));
  unmount();
  expect(held.signal()?.aborted).toBe(true);
});

test("the results come before the docked chat in the document, so the outcome heading is the first heading", async () => {
  show();
  await screen.findByRole("tab", { name: "Overview" });
  const heading = screen.getByRole("heading", { level: 2, name: HEADING });
  const dock = screen.getByRole("complementary", DOCK);
  expect(heading.compareDocumentPosition(dock) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
});

test("the lineage line sits under the heading once the run has loaded", async () => {
  show();
  const line = await screen.findByText(RUN_DETAIL.lineage!.text);
  expect(line.tagName).toBe("P");
  expect(line).toHaveClass("results-lineage");
  const heading = screen.getByRole("heading", { level: 2, name: HEADING });
  expect(heading.compareDocumentPosition(line) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
});

test("a run with no lineage shows no lineage line", async () => {
  show({ status: 200, json: { ...RAW_RUN_DETAIL, lineage: null } });
  await screen.findByRole("tab", { name: "Overview" });
  expect(document.querySelector(".results-lineage")).toBeNull();
});

test("the chat's cap is the one the screen is given", async () => {
  const { user } = show();
  const box = await screen.findByRole("textbox", { name: CHAT_BOX_LABEL });
  await user.type(box, "a");
  expect(within(screen.getByRole("complementary", DOCK)).getByText(`1 / ${CHAT_MAX_CHARS}`)).toBeInTheDocument();
});
