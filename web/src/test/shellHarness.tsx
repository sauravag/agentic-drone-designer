/**
 * Shared set-up for the Shell's tests (Shell.test.tsx and runMoment.test.tsx): routes, renderers, queries and the
 * stream and request helpers they both use.
 */
import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, vi } from "vitest";

import type { Meta, Schema } from "../api/types";
import { Shell } from "../app/Shell";
import { fakeFetch, type FakeRoutes } from "./fakeFetch";
import type { ControlledSse } from "./fakeStream";
import { RAW_JOB_EVENTS, RAW_RUN_DETAIL, REFERENCES, RUN_PAGE, SCHEMA, sseBody } from "./fixtures";

export const ENDURANCE = "Endurance (h)";
export const JOBS_PATH = "/api/jobs";
export const HISTORY_PATH = "/api/runs?page=1";
/** The fixture run's results: every finished run in these tests is this one, so its results screen can load. */
export const RESULTS: FakeRoutes = {
  "GET /api/runs/20261219T101500Z-g1-demo": { status: 200, json: RAW_RUN_DETAIL },
};
/** The first history row, "Coast watch" (converged, "Works"): the run the reopen tests open from the rail. */
export const COAST_ID = "20261218T090000Z-coast";
/**
 * Coast watch's results: the fixture run's JSON under the coast run's own id, so its chat keys on, and would post to,
 * the run that was opened.
 */
export const COAST_RESULTS: FakeRoutes = {
  [`GET /api/runs/${COAST_ID}`]: { status: 200, json: { ...RAW_RUN_DETAIL, run_id: COAST_ID } },
};
export const HISTORY: FakeRoutes = {
  [`GET ${HISTORY_PATH}`]: { status: 200, json: RUN_PAGE },
  [`GET ${JOBS_PATH}`]: { status: 200, json: { jobs: [] } },
  ...RESULTS,
};
export const EVENTS_J1 = "/api/jobs/j1/events";
/** j1 is accepted and its stream replays the whole fixture run, ending on "done". */
export const STARTED: FakeRoutes = {
  ...RESULTS,
  "POST /api/runs": { status: 202, json: { job_id: "j1", clarification: null } },
  [`GET ${EVENTS_J1}`]: { status: 200, sse: sseBody(RAW_JOB_EVENTS) },
};
export const FINISHED = "Design finished: Works";

/** Registers the per-test set-up and tear-down every Shell test file needs. */
export function useShellTestSetup(): void {
  beforeEach(() => {
    // jsdom has no layout, so it has no scrollIntoView; the thread calls it for each new entry.
    Element.prototype.scrollIntoView = vi.fn();
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });
}

/** `beforeRender` runs once the routes are in place, to hold one of them (see `holdRoute`). */
export function renderShell(meta: Meta, routes: FakeRoutes, schema: Schema = SCHEMA, beforeRender?: () => void) {
  const { calls } = fakeFetch({ ...HISTORY, ...routes });
  beforeRender?.();
  const user = userEvent.setup();
  render(<Shell meta={meta} schema={schema} references={REFERENCES} />);
  return { calls, user };
}

export const sheet = (): HTMLElement => screen.getByRole("complementary", { name: "Mission sheet" });
export const sheetDesign = (): HTMLElement => within(sheet()).getByRole("button", { name: "Design aircraft" });
export const sheetToggle = (): HTMLElement => within(sheet()).getByRole("button", { name: "Fields" });
// The sheet has a <header> too, so the top bar is found from its heading, the mission name.
export const topBar = (): HTMLElement => screen.getByRole("heading", { level: 1 }).closest("header") as HTMLElement;
export const finishedHeading = (): Promise<HTMLElement> => screen.findByRole("heading", { name: FINISHED });
export const designingHeading = (): Promise<HTMLElement> => screen.findByRole("heading", { name: "Designing" });

/** j1 is accepted and its stream stays open: the test pushes events into `sse`. */
export function streaming(sse: ControlledSse): FakeRoutes {
  return { ...STARTED, [`GET ${EVENTS_J1}`]: { response: () => sse.response() } };
}

/** Pushes the fixture events with these seqs into an open stream and lets the page apply them. */
export async function pushEvents(sse: ControlledSse, from: number, to: number): Promise<void> {
  await act(async () => {
    sse.push(sseBody(RAW_JOB_EVENTS.filter((e) => e.seq >= from && e.seq <= to)));
  });
}

/** As a browser does it: the page's promise rejects at once on an abort, whatever the server does with the request. */
function abortable(answer: Promise<Response>, signal: AbortSignal | null | undefined): Promise<Response> {
  if (signal === null || signal === undefined) return answer;
  const aborted = new Promise<never>((_resolve, reject) => {
    const refuse = (): void => reject(new DOMException("The operation was aborted.", "AbortError"));
    if (signal.aborted) refuse();
    else signal.addEventListener("abort", refuse, { once: true });
  });
  return Promise.race([answer, aborted]);
}

/**
 * Holds every request for `path` until the returned release is called: until then the server has not seen it. One the
 * page aborted still reaches the server on release.
 */
export function holdRoute(path: string): () => void {
  let release = (): void => undefined;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  const routed = globalThis.fetch;
  vi.stubGlobal("fetch", (input: RequestInfo | URL, init?: RequestInit) =>
    (input === path ? abortable(gate.then(() => routed(input, init)), init?.signal) : routed(input, init)));
  return () => release();
}

/**
 * A server that lists the job "j1" under Running now only once it has taken the start posted to `path`, as the real one
 * does. `watch` finds its row. Merge `routes` last: they answer that post too.
 */
export function jobOnceTaken(path: string) {
  let isTaken = false;
  const routes: FakeRoutes = {
    [`POST ${path}`]: () => {
      isTaken = true;
      return { status: 202, json: { job_id: "j1", clarification: null } };
    },
    [`GET ${JOBS_PATH}`]: () => ({ status: 200, json: { jobs: isTaken
      ? [{ job_id: "j1", state: "running", run_id: null, mission_name: "Coastal patrol" }] : [] } }),
  };
  return { routes, watch: () => screen.queryByRole("button", { name: "Watch Coastal patrol (running)" }) };
}

export async function setField(user: ReturnType<typeof userEvent.setup>, label: string, text: string): Promise<void> {
  const input = screen.getByLabelText(label);
  await user.clear(input);
  await user.type(input, text);
  await user.tab();
}
