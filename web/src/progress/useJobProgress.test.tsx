import { act, fireEvent, render, renderHook, screen } from "@testing-library/react";
import { StrictMode, useState } from "react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";

import { NETWORK_ERROR_MESSAGE } from "../api/client";
import { RAW_JOB_EVENTS, sseBody } from "../test/fixtures";
import { fakeFetch, type FakeCall, type FakeRoute, type FakeRoutes } from "../test/fakeFetch";
import { endedHeading } from "../run/runOutcome";
import { ControlledSse } from "../test/fakeStream";
import { CONNECTING_TEXT } from "./DesigningView";
import { jobEventsPath, MAX_RECONNECT_ATTEMPTS, RECONNECT_DELAYS_MS } from "./jobStream";
import { RunEnded } from "./RunEnded";
import { RunScreen, type EndedRun } from "./RunScreen";
import { useJobProgress } from "./useJobProgress";

const JOB = "j1";
const EVENTS_ROUTE = `GET ${jobEventsPath(JOB)}`;
const RUN_ID = "20261219T101500Z-g1-demo";
const RUN_PATH = `/api/runs/${RUN_ID}`;
const RUN_ROUTE = `GET ${RUN_PATH}`;
const NO_SUCH_JOB = "No such job (the server may have restarted since it was started).";
const GONE_404: FakeRoute = { status: 404, json: { error: "not_found", message: NO_SUCH_JOB } };
const NOT_CONVERGED_RUN = {
  run_id: RUN_ID,
  status: "not_converged",
  message: "The design did not close after 9 attempts.",
  summary: { verdict: { label: "Does not close" } },
  created_utc: "2026-12-19T10:15:00Z",
};
const NOW_MS = 7_777;
const CURRENT_STEP = { selector: ".designing-current" };
const LONGEST_DELAY_MS = RECONNECT_DELAYS_MS.at(-1)!;

let visibility: DocumentVisibilityState = "visible";

beforeEach(() => {
  vi.useFakeTimers();
  vi.spyOn(performance, "now").mockReturnValue(NOW_MS);
  visibility = "visible";
  vi.spyOn(document, "visibilityState", "get").mockImplementation(() => visibility);
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

/** Lets pending fetches and body reads run, without moving the clock. */
async function settle(): Promise<void> {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(0);
  });
}

async function advance(ms: number): Promise<void> {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

/** One answer per call, in order; the last one repeats. */
function inOrder(...answers: (() => FakeRoute)[]): () => FakeRoute {
  let call = 0;
  return () => answers[Math.min(call++, answers.length - 1)]!();
}

const events = (from: number, to: number) => RAW_JOB_EVENTS.filter((e) => e.seq >= from && e.seq <= to);
const sseRoute = (body: string): FakeRoute => ({ status: 200, sse: body });
const eventCalls = (calls: FakeCall[]) => calls.filter((c) => c.path === jobEventsPath(JOB));
const controlled = (stream: ControlledSse): FakeRoute => ({ response: () => stream.response() });

function watch(signal = new AbortController().signal, options: { strict?: boolean } = {}) {
  return renderHook(() => useJobProgress(JOB, signal), options.strict ? { wrapper: StrictMode } : undefined);
}

/** Fails every connection (unrouted fetch) until the watcher waits the longest delay. */
async function failUntilLongestDelay(): Promise<void> {
  await settle();
  for (const delay of RECONNECT_DELAYS_MS.slice(0, -1)) await advance(delay);
}

/** Fails every connection until the watcher gives up. */
async function failUntilGaveUp(): Promise<void> {
  await settle();
  for (let i = 1; i < MAX_RECONNECT_ATTEMPTS; i += 1) await advance(LONGEST_DELAY_MS);
}

function setVisibility(state: DocumentVisibilityState): void {
  visibility = state;
  act(() => {
    document.dispatchEvent(new Event("visibilitychange"));
  });
}

describe("useJobProgress", () => {
  test("streams the fixture to a finished outcome", async () => {
    fakeFetch({ [EVENTS_ROUTE]: sseRoute(sseBody(RAW_JOB_EVENTS)) });
    const { result } = watch();
    await settle();
    expect(result.current.progress.outcome).toMatchObject({ kind: "finished", runId: RUN_ID, statusLabel: "Works" });
    expect(result.current.progress.cards.length).toBeGreaterThan(0);
  });

  test("starts from a fresh state for the job", () => {
    fakeFetch({});
    const { result } = watch();
    expect(result.current.progress).toMatchObject({ jobId: JOB, lastSeq: -1, outcome: null, steps: [] });
  });

  test("an event's elapsed reading is anchored at performance.now()", async () => {
    fakeFetch({ [EVENTS_ROUTE]: sseRoute(sseBody(events(0, 2))) });
    const { result } = watch();
    await settle();
    expect(result.current.progress.elapsed).toEqual({ serverS: 0.4, receivedAt: NOW_MS });
  });

  test("a clock reading is anchored at performance.now()", async () => {
    fakeFetch({ [EVENTS_ROUTE]: sseRoute(sseBody(events(0, 2), 'event: clock\ndata: {"elapsed_s": 3.5}\n\n')) });
    vi.mocked(performance.now).mockReturnValue(NOW_MS + 1);
    const { result } = watch();
    await settle();
    expect(result.current.progress.elapsed).toEqual({ serverS: 3.5, receivedAt: NOW_MS + 1 });
  });

  test("a job the server forgot falls back to the run's own status", async () => {
    const first = new ControlledSse();
    const { calls } = fakeFetch({
      [EVENTS_ROUTE]: inOrder(() => controlled(first), () => GONE_404),
      [RUN_ROUTE]: { status: 200, json: NOT_CONVERGED_RUN },
    });
    const { result } = watch();
    await settle();
    first.push(sseBody(events(0, 6)));
    await settle();
    expect(result.current.progress.runId).toBe(RUN_ID);
    first.fail();
    await settle();
    await advance(RECONNECT_DELAYS_MS[0]);
    expect(calls.map((c) => c.path)).toContain(RUN_PATH);
    expect(result.current.progress.outcome).toMatchObject({
      kind: "finished",
      status: "not_converged",
      statusLabel: "Does not close",
      runId: RUN_ID,
    });
  });

  test("a dropped stream whose run reads interrupted on the server ends as Design interrupted", async () => {
    const first = new ControlledSse();
    fakeFetch({
      [EVENTS_ROUTE]: inOrder(() => controlled(first), () => GONE_404),
      [RUN_ROUTE]: { status: 200, json: { ...NOT_CONVERGED_RUN, status: "interrupted", message: null } },
    });
    const { result } = watch();
    await settle();
    first.push(sseBody(events(0, 6)));
    await settle();
    first.fail();
    await settle();
    await advance(RECONNECT_DELAYS_MS[0]);
    const { outcome } = result.current.progress;
    expect(outcome).toMatchObject({ kind: "failed", code: "interrupted", runId: RUN_ID });
    expect(endedHeading(outcome!)).toBe("Design interrupted");
  });

  test("a forgotten job without a run is lost with the server's words", async () => {
    const { calls } = fakeFetch({ [EVENTS_ROUTE]: GONE_404 });
    const { result } = watch();
    await settle();
    expect(result.current.progress.outcome).toEqual({ kind: "lost", jobId: JOB, runId: null, message: NO_SUCH_JOB });
    expect(calls.some((c) => c.path.startsWith("/api/runs/"))).toBe(false);
  });

  test("a forgotten job whose run still says running is lost with the gone message", async () => {
    fakeFetch({
      [EVENTS_ROUTE]: inOrder(() => sseRoute(sseBody(events(0, 6))), () => GONE_404),
      [RUN_ROUTE]: { status: 200, json: { ...NOT_CONVERGED_RUN, status: "running", summary: null } },
    });
    const { result } = watch();
    await settle();
    await advance(RECONNECT_DELAYS_MS[0]);
    expect(result.current.progress.outcome).toEqual({ kind: "lost", jobId: JOB, runId: RUN_ID, message: NO_SUCH_JOB });
  });

  test("a failed run-status read is lost with that failure's words", async () => {
    fakeFetch({ [EVENTS_ROUTE]: inOrder(() => sseRoute(sseBody(events(0, 6))), () => GONE_404) });
    const { result } = watch();
    await settle();
    await advance(RECONNECT_DELAYS_MS[0]);
    expect(result.current.progress.outcome).toEqual({
      kind: "lost",
      jobId: JOB,
      runId: RUN_ID,
      message: NETWORK_ERROR_MESSAGE,
    });
  });

  test("an abort while the run status is read applies no outcome", async () => {
    const scope = new AbortController();
    fakeFetch({
      [EVENTS_ROUTE]: inOrder(() => sseRoute(sseBody(events(0, 6))), () => GONE_404),
      [RUN_ROUTE]: () => {
        scope.abort(); // New design while the run status is on its way
        return { status: 200, json: NOT_CONVERGED_RUN };
      },
    });
    const { result } = watch(scope.signal);
    await settle();
    await advance(RECONNECT_DELAYS_MS[0]);
    expect(result.current.progress.connection.kind).toBe("gone");
    expect(result.current.progress.outcome).toBeNull();
  });

  test("an abort that rejects the run-status read applies no outcome and logs nothing", async () => {
    const scope = new AbortController();
    const consoleError = vi.spyOn(console, "error").mockImplementation(() => undefined);
    fakeFetch({
      [EVENTS_ROUTE]: inOrder(() => sseRoute(sseBody(events(0, 6))), () => GONE_404),
      [RUN_ROUTE]: () => {
        scope.abort();
        throw new DOMException("The operation was aborted.", "AbortError");
      },
    });
    const { result } = watch(scope.signal);
    await settle();
    await advance(RECONNECT_DELAYS_MS[0]);
    expect(result.current.progress.outcome).toBeNull();
    expect(consoleError).not.toHaveBeenCalled();
  });

  test("returning to the tab after the outcome, or after gone, makes no fetch", async () => {
    const { calls } = fakeFetch({ [EVENTS_ROUTE]: sseRoute(sseBody(RAW_JOB_EVENTS)) });
    const { result, unmount } = watch();
    await settle();
    expect(result.current.progress.outcome).not.toBeNull();
    setVisibility("visible");
    await settle();
    expect(eventCalls(calls)).toHaveLength(1);
    unmount();
    const gone = fakeFetch({ [EVENTS_ROUTE]: GONE_404 });
    const forgotten = watch();
    await settle();
    expect(forgotten.result.current.progress.connection.kind).toBe("gone");
    setVisibility("visible");
    await settle();
    expect(eventCalls(gone.calls)).toHaveLength(1);
  });

  test("returning to the tab reconnects a stream that was retrying", async () => {
    const { calls } = fakeFetch({});
    const { result } = watch();
    await failUntilLongestDelay();
    expect(result.current.progress.connection).toMatchObject({ kind: "retrying", delayMs: LONGEST_DELAY_MS });
    const before = eventCalls(calls).length;
    setVisibility("hidden");
    expect(eventCalls(calls)).toHaveLength(before);
    setVisibility("visible");
    expect(eventCalls(calls)).toHaveLength(before + 1);
  });

  test("returning to the tab reconnects a stream that gave up", async () => {
    const { calls } = fakeFetch({});
    const { result } = watch();
    await failUntilGaveUp();
    expect(result.current.progress.connection.kind).toBe("gave_up");
    const before = eventCalls(calls).length;
    setVisibility("visible");
    expect(eventCalls(calls)).toHaveLength(before + 1);
  });

  test("showing the tab with a live stream does not reconnect", async () => {
    const stream = new ControlledSse();
    const { calls } = fakeFetch({ [EVENTS_ROUTE]: controlled(stream) });
    const { result } = watch();
    await settle();
    expect(result.current.progress.connection.kind).toBe("live");
    setVisibility("visible");
    expect(eventCalls(calls)).toHaveLength(1);
  });

  test("reconnectNow connects at once after giving up", async () => {
    const { calls } = fakeFetch({});
    const { result } = watch();
    await failUntilGaveUp();
    const before = eventCalls(calls).length;
    act(() => result.current.reconnectNow());
    expect(eventCalls(calls)).toHaveLength(before + 1);
  });

  test("aborting the signal stops every update", async () => {
    const stream = new ControlledSse();
    fakeFetch({ [EVENTS_ROUTE]: controlled(stream) });
    const scope = new AbortController();
    const { result } = watch(scope.signal);
    await settle();
    stream.push(sseBody(events(0, 2)));
    await settle();
    const before = result.current.progress;
    act(() => scope.abort());
    stream.push(sseBody(events(3, 20)));
    setVisibility("visible");
    await advance(LONGEST_DELAY_MS);
    expect(result.current.progress).toBe(before);
    expect(stream.cancelled).toBe(true);
  });

  test("under StrictMode only one connection stays live", async () => {
    const streams: ControlledSse[] = [];
    const { calls } = fakeFetch({
      [EVENTS_ROUTE]: {
        response: () => {
          const stream = new ControlledSse();
          streams.push(stream);
          return stream.response();
        },
      },
    });
    const { result, unmount } = watch(undefined, { strict: true });
    await settle();
    const live = eventCalls(calls).filter((c) => c.init.signal?.aborted === false);
    expect(live).toHaveLength(1);
    streams.at(-1)!.push(sseBody(events(0, 2)));
    await settle();
    expect(result.current.progress.lastSeq).toBe(2);
    unmount();
    expect(eventCalls(calls).every((c) => c.init.signal?.aborted === true)).toBe(true);
  });

  test("unmounting aborts the connection though the scope stays open", async () => {
    const stream = new ControlledSse();
    fakeFetch({ [EVENTS_ROUTE]: controlled(stream) });
    const scope = new AbortController();
    const { unmount } = watch(scope.signal);
    await settle();
    unmount();
    await settle();
    expect(scope.signal.aborted).toBe(false);
    expect(stream.cancelled).toBe(true);
  });
});

describe("RunScreen", () => {
  const SIGNAL = new AbortController().signal;
  const screenFor = (jobId: string, onEnded: (ended: EndedRun) => void) => (
    <RunScreen jobId={jobId} missionName="Coast watch" signal={SIGNAL} onEnded={onEnded} />
  );

  function showRun(routes: FakeRoutes) {
    const { calls } = fakeFetch(routes);
    const onEnded = vi.fn<(ended: EndedRun) => void>();
    const view = render(screenFor(JOB, onEnded));
    return { ...view, calls, onEnded };
  }

  test("renders the Designing view and calls onEnded once with the outcome", async () => {
    const { onEnded, rerender } = showRun({ [EVENTS_ROUTE]: sseRoute(sseBody(RAW_JOB_EVENTS)) });
    expect(screen.getByRole("heading", { name: "Designing" })).toHaveFocus();
    await settle();
    rerender(screenFor(JOB, onEnded));
    expect(onEnded).toHaveBeenCalledTimes(1);
    const ended = onEnded.mock.calls[0]![0];
    expect(ended.outcome).toMatchObject({ kind: "finished", statusLabel: "Works" });
    expect(ended.progress.phase).toBe("ended");
    expect(ended.progress.outcome).toBe(ended.outcome);
    expect(ended.shouldTakeFocus).toBe(true);
  });

  test("does not take the focus when it was outside the run view", async () => {
    fakeFetch({ [EVENTS_ROUTE]: sseRoute(sseBody(RAW_JOB_EVENTS)) });
    const onEnded = vi.fn<(ended: EndedRun) => void>();
    render(
      <>
        <button type="button">Rail run</button>
        {screenFor(JOB, onEnded)}
      </>,
    );
    screen.getByRole("button", { name: "Rail run" }).focus();
    await settle();
    expect(onEnded.mock.calls[0]![0].shouldTakeFocus).toBe(false);
  });

  test("takes the focus from this job's own rail row, never from another job's", async () => {
    fakeFetch({ [EVENTS_ROUTE]: sseRoute(sseBody(RAW_JOB_EVENTS)) });
    const onEnded = vi.fn<(ended: EndedRun) => void>();
    const { unmount } = render(
      <>
        <span data-job-id={JOB} tabIndex={-1}>This job</span>
        <span data-job-id="other" tabIndex={-1}>Other job</span>
        {screenFor(JOB, onEnded)}
      </>,
    );
    screen.getByText("This job").focus();
    await settle();
    expect(onEnded.mock.calls[0]![0].shouldTakeFocus).toBe(true);
    unmount();

    fakeFetch({ [EVENTS_ROUTE]: sseRoute(sseBody(RAW_JOB_EVENTS)) });
    const onOther = vi.fn<(ended: EndedRun) => void>();
    render(
      <>
        <span data-job-id="other" tabIndex={-1}>Other job</span>
        {screenFor(JOB, onOther)}
      </>,
    );
    screen.getByText("Other job").focus();
    await settle();
    expect(onOther.mock.calls[0]![0].shouldTakeFocus).toBe(false);
  });

  test("takes the focus when nothing had it", async () => {
    const { onEnded } = showRun({ [EVENTS_ROUTE]: sseRoute(sseBody(RAW_JOB_EVENTS)) });
    (document.activeElement as HTMLElement).blur();
    expect(document.activeElement).toBe(document.body);
    await settle();
    expect(onEnded.mock.calls[0]![0].shouldTakeFocus).toBe(true);
  });

  test("a gone job ends lost with the server's message", async () => {
    const { onEnded } = showRun({ [EVENTS_ROUTE]: GONE_404 });
    await settle();
    expect(onEnded).toHaveBeenCalledTimes(1);
    expect(onEnded.mock.calls[0]![0].outcome).toEqual({ kind: "lost", jobId: JOB, runId: null, message: NO_SUCH_JOB });
  });

  test("watching another job starts from a fresh state", async () => {
    const stream = new ControlledSse();
    const { rerender, onEnded } = showRun({ [EVENTS_ROUTE]: controlled(stream) });
    await settle();
    stream.push(sseBody(events(0, 6)));
    await settle();
    expect(screen.getByText(/^Step 2 of 6/, CURRENT_STEP)).toBeInTheDocument();
    rerender(screenFor("j2", onEnded));
    expect(screen.queryByText(/^Step 2 of 6/, CURRENT_STEP)).toBeNull();
    expect(screen.getByText(CONNECTING_TEXT)).toBeInTheDocument();
    expect(stream.cancelled).toBe(true);
  });

  test("after a switch to job B, job A's late events are ignored", async () => {
    const streamA = new ControlledSse();
    const streamB = new ControlledSse();
    const { rerender, onEnded } = showRun({
      [EVENTS_ROUTE]: controlled(streamA),
      [`GET ${jobEventsPath("j2")}`]: controlled(streamB),
    });
    await settle();
    rerender(screenFor("j2", onEnded));
    await settle();
    streamA.push(sseBody(RAW_JOB_EVENTS));
    await settle();
    expect(screen.queryByText(/^Step \d of 6/, CURRENT_STEP)).toBeNull();
    expect(screen.getByRole("list", { name: "Steps" })).toBeEmptyDOMElement();
    expect(onEnded).not.toHaveBeenCalled();
    streamB.push(sseBody(events(0, 2)));
    await settle();
    expect(screen.getByText(/^Step 1 of 6/, CURRENT_STEP)).toBeInTheDocument();
  });

  test("the outcome is said exactly once across the swap: by the focused heading, not also by a region", async () => {
    const stream = new ControlledSse();
    fakeFetch({ [EVENTS_ROUTE]: controlled(stream) });
    const spoken = recordStatusTexts();
    render(<SwappingShell />);
    await settle();
    stream.push(sseBody(events(0, 6)));
    await settle();
    stream.push(sseBody(events(7, 20)));
    await settle();
    spoken.stop();
    expect(spoken.texts).toContain("Step 2 of 6: picking parts"); // the Designing view's region is observed too
    expect(screen.getByRole("heading", { level: 2, name: "Design finished: Works" })).toBeInTheDocument();
    // Focus was in the run view, so the ended heading takes it and is read; no status region repeats it.
    expect(screen.getByRole("heading", { level: 2, name: "Design finished: Works" })).toHaveFocus();
    expect(spoken.texts.filter((text) => text.startsWith("Design finished"))).toHaveLength(0);
  });

  test("the Reconnect button reconnects a stream that gave up", async () => {
    const { calls } = showRun({});
    await failUntilGaveUp();
    const before = eventCalls(calls).length;
    fireEvent.click(screen.getByRole("button", { name: "Reconnect" }));
    expect(eventCalls(calls)).toHaveLength(before + 1);
  });
});

/** A shell that swaps the run view for the ended panel on onEnded, as the app shell does. */
function SwappingShell() {
  const [ended, setEnded] = useState<EndedRun | null>(null);
  const [signal] = useState(() => new AbortController().signal);
  if (ended !== null) return <RunEnded ended={ended} onBackToSheet={() => undefined} />;
  return <RunScreen jobId={JOB} missionName="Coast watch" signal={signal} onEnded={setEnded} />;
}

/** Every text any status region is given, in order, including regions removed in the same commit. */
function recordStatusTexts(): { texts: string[]; stop: () => void } {
  const texts: string[] = [];
  const record = (records: MutationRecord[]): void => {
    for (const { target } of records) {
      const element = target instanceof Element ? target : target.parentElement;
      const region = element?.closest('[role="status"]');
      if (region && region.textContent) texts.push(region.textContent);
    }
  };
  const observer = new MutationObserver(record);
  observer.observe(document.body, { subtree: true, childList: true, characterData: true });
  return {
    texts,
    stop: () => {
      record(observer.takeRecords());
      observer.disconnect();
    },
  };
}
