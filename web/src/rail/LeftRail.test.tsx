import { act, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, expect, test, vi } from "vitest";

import { NETWORK_ERROR_MESSAGE } from "../api/client";
import type { ActiveJob, Meta, RunListItem } from "../api/types";
import { fakeFetch } from "../test/fakeFetch";
import { META_DOCKER, META_HOST, RUN_PAGE, RUN_PAGE_2 } from "../test/fixtures";
import { LeftRail, LOAD_MORE_FAILED_PREFIX, SHOW_MORE, showingText, STATUS_TONES } from "./LeftRail";
import railCss from "./LeftRail.css?raw";
import { useRunHistory } from "./useRunHistory";

const INTERRUPTED: RunListItem = {
  run_id: "20261218T060000Z_cut",
  mission_name: "Cut short",
  created_utc: "2026-12-18T06:00:00Z",
  status: "interrupted",
  status_label: "Interrupted",
  depth: null,
  iterations: null,
  parent_run_id: null,
  change_label: null,
  change_text: null,
};

interface RailOptions {
  history?: RunListItem[];
  historyError?: string | null;
  historyHasMore?: boolean;
  onNewDesign?: () => void;
  meta?: Meta;
  activeJobs?: ActiveJob[];
  activeJobsError?: string | null;
  watchingJobId?: string | null;
  onWatch?: (job: ActiveJob) => void;
  openRunId?: string | null;
  onOpenRun?: (run: RunListItem) => void;
  historyTotal?: number | null;
  isLoadingMore?: boolean;
  loadMoreError?: string | null;
  onLoadMore?: () => void;
}

/** The props a rail needs for opening runs and paging, none of which a test of something else cares about. */
const NO_PAGING = { openRunId: null, onOpenRun: () => undefined, historyTotal: null, isLoadingMore: false,
  loadMoreError: null, onLoadMore: () => undefined } as const;

function renderRail(options: RailOptions = {}): void {
  render(
    <LeftRail
      draftName="New mission"
      history={options.history ?? RUN_PAGE.items}
      historyError={options.historyError ?? null}
      historyHasMore={options.historyHasMore ?? false}
      meta={options.meta ?? META_HOST}
      onNewDesign={options.onNewDesign ?? (() => undefined)}
      activeJobs={options.activeJobs ?? []}
      activeJobsError={options.activeJobsError ?? null}
      watchingJobId={options.watchingJobId ?? null}
      isDraftCurrent={(options.watchingJobId ?? null) === null}
      onWatch={options.onWatch ?? (() => undefined)}
      openRunId={options.openRunId ?? null}
      onOpenRun={options.onOpenRun ?? (() => undefined)}
      historyTotal={options.historyTotal ?? null}
      isLoadingMore={options.isLoadingMore ?? false}
      loadMoreError={options.loadMoreError ?? null}
      onLoadMore={options.onLoadMore ?? (() => undefined)}
    />,
  );
}

/** The rail with every prop defaulted, for tests that rerender or wrap it. */
function RailWith(props: Partial<React.ComponentProps<typeof LeftRail>>): JSX.Element {
  return <LeftRail draftName="New mission" history={RUN_PAGE.items} historyError={null} historyHasMore={false}
    meta={META_HOST} onNewDesign={() => undefined} activeJobs={[]} activeJobsError={null} watchingJobId={null}
    isDraftCurrent onWatch={() => undefined} {...NO_PAGING} {...props} />;
}

function earlierRow(name: string): HTMLElement {
  const earlier = screen.getByRole("list", { name: "Earlier" });
  return within(earlier).getByText(name).closest("li")!;
}

function toneOf(row: HTMLElement): string | null {
  return row.querySelector("[data-tone]")!.getAttribute("data-tone");
}

afterEach(() => {
  vi.unstubAllGlobals();
});

test("lists earlier runs with their status words, the error status included", () => {
  renderRail();

  const nav = screen.getByRole("navigation", { name: "Designs" });
  expect(within(nav).getByText("ISR-Forge")).toBeInTheDocument();
  expect(within(nav).getByText("An agentic drone designer")).toBeInTheDocument();
  expect(within(screen.getByRole("list", { name: "Designs" })).getByText("New mission")).toBeInTheDocument();

  const works = earlierRow("Coast watch");
  expect(within(works).getByText("Works")).toBeInTheDocument();
  expect(toneOf(works)).toBe("good");

  const error = earlierRow("Ridge survey");
  expect(within(error).getByText("Error")).toBeInTheDocument();
  expect(toneOf(error)).toBe("bad");
  expect(error.querySelector("[data-tone]")).toHaveAttribute("aria-hidden", "true");

  const earlier = screen.getByRole("list", { name: "Earlier" });
  expect(within(earlier).queryAllByRole("link")).toHaveLength(0);
});

test("an unknown status renders neutral with the API's label", () => {
  renderRail();
  const odd = earlierRow("Odd one");
  expect(within(odd).getByText("Mystery")).toBeInTheDocument();
  expect(toneOf(odd)).toBe("neutral");
});

test("an interrupted run reads as interrupted, with a warning tone", () => {
  renderRail({ history: [INTERRUPTED] });
  const row = earlierRow("Cut short");
  expect(within(row).getByText("Interrupted")).toBeInTheDocument();
  expect(toneOf(row)).toBe("warn");
});

test("a run with a blank name still reads sensibly", () => {
  renderRail({ history: [{ ...INTERRUPTED, mission_name: "  " }] });
  expect(earlierRow("Untitled mission")).toBeInTheDocument();
});

test("status tones cover every Phase 1 status", () => {
  expect(STATUS_TONES).toEqual({
    converged: "good",
    ok: "good",
    converged_sitl_failed: "warn",
    not_converged: "warn",
    interrupted: "warn",
    error: "bad",
    running: "neutral",
  });
});

test("hostile run names render as text", () => {
  renderRail({ history: [{ ...INTERRUPTED, mission_name: "<img src=x onerror=alert(1)>" }] });
  expect(screen.getByText("<img src=x onerror=alert(1)>")).toBeInTheDocument();
  expect(document.querySelector("img")).toBeNull();
});

test("a history failure says so", () => {
  renderRail({ history: [], historyError: NETWORK_ERROR_MESSAGE });
  expect(screen.getByText(`History unavailable: ${NETWORK_ERROR_MESSAGE}`)).toBeInTheDocument();
});

test("the footer says what this machine can run", () => {
  renderRail();
  expect(screen.getByText("OpenVSP · VSPAERO not available here")).toBeInTheDocument();
  expect(screen.getByText("ArduPilot SITL not available here")).toBeInTheDocument();
  expect(screen.getByText("LLM none")).toBeInTheDocument();
});

test("the footer names the LLM and the tools when they are there", () => {
  renderRail({ meta: META_DOCKER });
  expect(screen.getByText("OpenVSP · VSPAERO available")).toBeInTheDocument();
  expect(screen.getByText("ArduPilot SITL available")).toBeInTheDocument();
  expect(screen.getByText("LLM OpenRouter · test-model available")).toBeInTheDocument();
});

test("New design calls onNewDesign", async () => {
  const onNewDesign = vi.fn();
  const user = userEvent.setup();
  renderRail({ onNewDesign });

  await user.click(screen.getByRole("button", { name: "New design" }));
  expect(onNewDesign).toHaveBeenCalledTimes(1);

  // Keyboard: the button has focus after the click, and Enter presses it.
  expect(screen.getByRole("button", { name: "New design" })).toHaveFocus();
  await user.keyboard("{Enter}");
  expect(onNewDesign).toHaveBeenCalledTimes(2);
});

test("useRunHistory loads the first page once", async () => {
  const { calls } = fakeFetch({ "GET /api/runs?page=1": { status: 200, json: RUN_PAGE } });

  const { result, rerender } = renderHook(() => useRunHistory());
  await waitFor(() => expect(result.current.items).toHaveLength(3));
  rerender();

  expect(result.current.error).toBeNull();
  expect(result.current.hasMore).toBe(false);
  expect(calls).toHaveLength(1);
});

test("useRunHistory reports a failure as readable text", async () => {
  fakeFetch({});
  const { result } = renderHook(() => useRunHistory());
  await waitFor(() => expect(result.current.error).toBe(NETWORK_ERROR_MESSAGE));
  expect(result.current.items).toEqual([]);
});

test("useRunHistory aborts on unmount and ignores the late answer", async () => {
  const { calls } = fakeFetch({ "GET /api/runs?page=1": { status: 200, json: RUN_PAGE } });
  const { result, unmount } = renderHook(() => useRunHistory());

  unmount();
  await Promise.resolve();

  expect(calls[0]!.init.signal?.aborted).toBe(true);
  expect(result.current).toMatchObject({ items: [], error: null, hasMore: false, refresh: expect.any(Function) });
});

test("more runs than shown says how many, instead of cutting the list off silently", () => {
  renderRail({ historyHasMore: true, historyTotal: 4 });
  expect(screen.getByText("Showing 3 of 4.")).toBeInTheDocument();
  expect(showingText(3, 4)).toBe("Showing 3 of 4.");
  expect(screen.getByRole("button", { name: "Show more designs" })).toBeInTheDocument();
});

test("a complete history has no count note and no Show more", () => {
  renderRail();
  expect(screen.queryByText(/^Showing /)).toBeNull();
  expect(screen.queryByRole("button", { name: SHOW_MORE })).toBeNull();
});

test("useRunHistory passes on that the server has more runs", async () => {
  fakeFetch({ "GET /api/runs?page=1": { status: 200, json: { ...RUN_PAGE, total: 80, has_more: true } } });
  const { result } = renderHook(() => useRunHistory());
  await waitFor(() => expect(result.current.hasMore).toBe(true));
});

test("the nav takes its name from the visible Designs heading", () => {
  renderRail();
  const nav = screen.getByRole("navigation", { name: "Designs" });
  expect(nav).not.toHaveAttribute("aria-label");
  const heading = document.getElementById(nav.getAttribute("aria-labelledby")!);
  expect(heading).toHaveTextContent("Designs");
  expect(heading?.tagName).toBe("H2");
});

test("the earlier list scrolls and is reachable from the keyboard", () => {
  renderRail();
  const earlier = screen.getByRole("list", { name: "Earlier" });
  expect(earlier).toHaveAttribute("tabindex", "0");
  expect(railCss).toMatch(/\.rail-earlier\s*{[^}]*overflow-y:\s*auto/);
});

test("the rail's colours all come from tokens", () => {
  expect(railCss).not.toMatch(/#[0-9a-f]{3,8}\b/i);
});

const RUNNING_JOB: ActiveJob = { job_id: "j1", state: "running", run_id: "r1", mission_name: "Coastal patrol" };
const QUEUED_JOB: ActiveJob = { job_id: "j2", state: "queued", run_id: null, mission_name: "" };

test("lists running and queued jobs, and Watch opens one", async () => {
  const onWatch = vi.fn();
  const user = userEvent.setup();
  renderRail({ activeJobs: [RUNNING_JOB, QUEUED_JOB], watchingJobId: "j1", onWatch });

  expect(screen.getByRole("heading", { name: "Running now" })).toBeInTheDocument();
  const list = screen.getByRole("list", { name: "Running now" });
  expect(within(list).getAllByRole("listitem")).toHaveLength(2);
  expect(screen.getByText("Coastal patrol · Running").closest("[aria-current]")).not.toBeNull();
  expect(within(list).queryByRole("button", { name: "Watch Coastal patrol (running)" })).toBeNull();
  expect(screen.getByText("Untitled mission · Queued")).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Watch Untitled mission (queued)" }));
  expect(onWatch).toHaveBeenCalledWith(expect.objectContaining({ job_id: "j2" }));
});

test("no unfinished jobs, no Running now heading", () => {
  renderRail();
  expect(screen.queryByRole("heading", { name: "Running now" })).toBeNull();
});

test("a hostile mission name renders literally", () => {
  renderRail({ activeJobs: [{ ...QUEUED_JOB, mission_name: "<img src=x onerror=alert(1)>" }] });
  expect(screen.getByRole("button", { name: "Watch <img src=x onerror=alert(1)> (queued)" })).toBeInTheDocument();
  expect(document.querySelector("img")).toBeNull();
});

test("useRunHistory refresh refetches page 1 and aborts the previous request", async () => {
  const { calls } = fakeFetch({ "GET /api/runs?page=1": { status: 200, json: RUN_PAGE } });
  const { result } = renderHook(() => useRunHistory());
  await waitFor(() => expect(result.current.items).toHaveLength(RUN_PAGE.items.length));
  act(() => result.current.refresh());
  await waitFor(() => expect(calls).toHaveLength(2));
  expect(calls[0]!.init.signal?.aborted).toBe(true);
});

test("same-named jobs are told apart by their state in the Watch name", () => {
  renderRail({ activeJobs: [RUNNING_JOB, { ...QUEUED_JOB, mission_name: "Coastal patrol" }] });
  expect(screen.getByRole("button", { name: "Watch Coastal patrol (running)" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Watch Coastal patrol (queued)" })).toBeInTheDocument();
});

test("only one item is current: watching a job takes it from the draft", () => {
  renderRail({ activeJobs: [RUNNING_JOB], watchingJobId: "j1" });
  expect(document.querySelectorAll('[aria-current="true"]')).toHaveLength(1);
  const draft = within(screen.getByRole("list", { name: "Designs" })).getByText("New mission").closest("li")!;
  expect(draft).not.toHaveAttribute("aria-current");
});

test("nothing is current while a run's outcome is shown and its row is gone: never the draft", () => {
  render(<LeftRail draftName="New mission" history={[]} historyError={null} historyHasMore={false} meta={META_HOST}
    onNewDesign={() => undefined} activeJobs={[]} activeJobsError={null} watchingJobId={null} isDraftCurrent={false}
    onWatch={() => undefined} {...NO_PAGING} />);
  expect(document.querySelectorAll('[aria-current="true"]')).toHaveLength(0);
});

test("the draft is current when no job is watched", () => {
  renderRail({ activeJobs: [RUNNING_JOB] });
  expect(document.querySelectorAll('[aria-current="true"]')).toHaveLength(1);
});

test("choosing Watch moves focus to the watched row, as its button unmounts", async () => {
  const user = userEvent.setup();
  const jobs = [RUNNING_JOB, QUEUED_JOB];
  const props = { draftName: "New mission", history: [], historyError: null, historyHasMore: false, meta: META_HOST,
    onNewDesign: () => undefined, activeJobs: jobs, activeJobsError: null, ...NO_PAGING };
  function Harness(): JSX.Element {
    const [watching, setWatching] = useState<string | null>(null);
    return <LeftRail {...props} watchingJobId={watching} isDraftCurrent={watching === null}
      onWatch={(job) => setWatching(job.job_id)} />;
  }
  render(<Harness />);
  await user.click(screen.getByRole("button", { name: "Watch Coastal patrol (running)" }));
  const row = screen.getByText("Coastal patrol · Running");
  expect(row).toHaveAttribute("tabindex", "-1");
  expect(row).toHaveFocus();
});

test("a watched job chosen elsewhere (auto-resume) leaves focus where it was", () => {
  const props = { draftName: "New mission", history: [], historyError: null, historyHasMore: false, meta: META_HOST,
    onNewDesign: () => undefined, activeJobs: [RUNNING_JOB, QUEUED_JOB], activeJobsError: null, onWatch: () => undefined, ...NO_PAGING };
  const { rerender } = render(<LeftRail {...props} watchingJobId={null} isDraftCurrent />);
  const newDesign = screen.getByRole("button", { name: "New design" });
  newDesign.focus();

  rerender(<LeftRail {...props} watchingJobId={RUNNING_JOB.job_id} isDraftCurrent={false} />);

  expect(screen.getByText("Coastal patrol · Running")).not.toHaveFocus();
  expect(newDesign).toHaveFocus();
});

test("a failed refresh of the running list says so, with or without jobs", () => {
  renderRail({ activeJobs: [RUNNING_JOB], activeJobsError: "boom" });
  expect(screen.getByText("Couldn't refresh running designs.")).toBeInTheDocument();
  expect(screen.getByText("Coastal patrol · Running")).toBeInTheDocument();
});

test("no error, no refresh note", () => {
  renderRail({ activeJobs: [RUNNING_JOB] });
  expect(screen.queryByText("Couldn't refresh running designs.")).toBeNull();
});

test("a load then a failed refresh keeps the history shown and sets the error", async () => {
  let round = 0;
  fakeFetch({ "GET /api/runs?page=1": () => (round++ === 0 ? { status: 200, json: RUN_PAGE } : { status: 200, text: "<html>" }) });
  const { result } = renderHook(() => useRunHistory());
  await waitFor(() => expect(result.current.items).toHaveLength(RUN_PAGE.items.length));
  act(() => result.current.refresh());
  await waitFor(() => expect(result.current.error).not.toBeNull());
  expect(result.current.items).toHaveLength(RUN_PAGE.items.length);
});

test("an earlier run is a button that opens it", async () => {
  const onOpenRun = vi.fn();
  const user = userEvent.setup();
  renderRail({ onOpenRun });

  await user.click(screen.getByRole("button", { name: /Coast watch/ }));

  expect(onOpenRun).toHaveBeenCalledTimes(1);
  expect(onOpenRun).toHaveBeenCalledWith(RUN_PAGE.items[0]);
});

test("an earlier run opens from the keyboard", async () => {
  const onOpenRun = vi.fn();
  const user = userEvent.setup();
  renderRail({ onOpenRun });

  await user.tab(); // New design
  screen.getByRole("button", { name: /Coast watch/ }).focus();
  await user.keyboard("{Enter}");

  expect(onOpenRun).toHaveBeenCalledWith(RUN_PAGE.items[0]);
});

test("the open run's row is current, and no other earlier row is", () => {
  renderRail({ openRunId: RUN_PAGE.items[0]!.run_id });
  const coast = earlierRow("Coast watch");
  expect(coast).toHaveAttribute("aria-current", "true");
  expect(coast).toHaveClass("is-current");
  for (const name of ["Ridge survey", "Odd one"]) {
    expect(earlierRow(name)).not.toHaveAttribute("aria-current");
    expect(earlierRow(name)).not.toHaveClass("is-current");
  }
});

test("each row shows where it came from", () => {
  renderRail();
  expect(within(earlierRow("Ridge survey")).getByText("from description")).toBeInTheDocument();
  expect(within(earlierRow("Odd one")).getByText("Longer endurance (from run 20261218T080000Z-ridge, edited)"))
    .toBeInTheDocument();
  expect(earlierRow("Coast watch").querySelector(".rail-change")).toBeNull();
});

test("a hostile change text renders as text", () => {
  renderRail({ history: [{ ...INTERRUPTED, change_text: "<img src=x onerror=alert(1)>" }] });
  expect(screen.getByText("<img src=x onerror=alert(1)>")).toBeInTheDocument();
  expect(document.querySelector("img")).toBeNull();
});

test("a running row is not a button", async () => {
  const onOpenRun = vi.fn();
  const user = userEvent.setup();
  const running: RunListItem = { ...INTERRUPTED, status: "running", status_label: "Running", mission_name: "Still going" };
  renderRail({ history: [running], onOpenRun });

  const row = earlierRow("Still going");
  expect(within(row).queryByRole("button")).toBeNull();
  await user.click(within(row).getByText("Still going"));
  expect(onOpenRun).not.toHaveBeenCalled();
});

test("show more says how many are shown, asks for more, and marks itself busy while it loads", async () => {
  const onLoadMore = vi.fn();
  const user = userEvent.setup();
  const { rerender } = render(<RailWith historyHasMore historyTotal={4} onLoadMore={onLoadMore} />);

  await user.click(screen.getByRole("button", { name: SHOW_MORE }));
  expect(onLoadMore).toHaveBeenCalledTimes(1);
  expect(screen.getByRole("button", { name: SHOW_MORE })).not.toHaveAttribute("aria-busy", "true");

  rerender(<RailWith historyHasMore historyTotal={4} isLoadingMore onLoadMore={onLoadMore} />);
  expect(screen.getByRole("button", { name: SHOW_MORE })).toHaveAttribute("aria-busy", "true");
});

test("after show more, focus moves to the first new row's button", async () => {
  const user = userEvent.setup();
  function Harness(): JSX.Element {
    const [history, setHistory] = useState<RunListItem[]>(RUN_PAGE.items);
    const [isLoading, setIsLoading] = useState(false);
    const onLoadMore = (): void => {
      setIsLoading(true);
      setTimeout(() => {
        setHistory([...RUN_PAGE.items, ...RUN_PAGE_2.items]);
        setIsLoading(false);
      }, 0);
    };
    return <RailWith history={history} historyHasMore={history.length < 4} historyTotal={4} isLoadingMore={isLoading}
      onLoadMore={onLoadMore} />;
  }
  render(<Harness />);
  expect(screen.getByText("Showing 3 of 4.")).toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: SHOW_MORE }));

  await waitFor(() => expect(screen.getByRole("button", { name: /Older mission/ })).toHaveFocus());
  expect(screen.queryByRole("button", { name: SHOW_MORE })).toBeNull();
});

test("a failed show more says so and keeps the rows and the button", () => {
  renderRail({ historyHasMore: true, historyTotal: 4, loadMoreError: NETWORK_ERROR_MESSAGE });
  expect(screen.getByText(`${LOAD_MORE_FAILED_PREFIX} ${NETWORK_ERROR_MESSAGE}`)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: SHOW_MORE })).toBeInTheDocument();
  expect(earlierRow("Coast watch")).toBeInTheDocument();
});

test("the copy is the plan's", () => {
  expect(SHOW_MORE).toBe("Show more designs");
  expect(LOAD_MORE_FAILED_PREFIX).toBe("Couldn't load more designs:");
});

test("the open row is a full-width button with a focus ring", () => {
  expect(railCss).toMatch(/\.rail-open\s*{[^}]*width:\s*100%/);
  expect(railCss).toMatch(/\.rail-open:focus-visible\s*{[^}]*2px solid var\(--focus\)/);
  expect(railCss).toMatch(/\.rail-change\s*{[^}]*color:\s*var\(--muted\)/);
});
