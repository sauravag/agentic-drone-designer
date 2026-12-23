/** Shared set-up for the results screen's follow-up tests: the screen on a planted run, with its routes. */
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";

import type { Meta, RerunDraft } from "../api/types";
import type { ShownRun } from "../progress/RunScreen";
import { ResultsScreen } from "../results/ResultsScreen";
import { fakeFetch, type FakeRoutes } from "./fakeFetch";
import { META_DOCKER, rawRunDetail } from "./fixtures";

export const RUN_ID = "20261219T101500Z-g1-demo";
export const EXPLORE_PATH = `/api/runs/${RUN_ID}/explore`;
export const DRAFT_PATH = `/api/runs/${RUN_ID}/rerun/draft`;
export const CHAT_PATH = `/api/runs/${RUN_ID}/chat`;
const HEADING = "Design finished: Works";

export const FINISHED_RUN: ShownRun = {
  outcome: { kind: "finished", jobId: null, runId: RUN_ID, status: "converged", statusLabel: "Works", message: null,
    elapsedS: null },
  progress: null, shouldTakeFocus: true,
};

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type RawRun = Record<string, any>;

/** The fixture run before anyone explored it: no alternatives, and only its question and explore chips. */
export function unexploredRun(): RawRun {
  const raw = rawRunDetail();
  return { ...raw, options: { ...raw.options, alternatives: null },
    suggestions: raw.suggestions.filter((chip: { kind: string }) => chip.kind !== "review") };
}

/** Renders the screen and waits for the run. `beforeRender` runs once the routes are in place (see `holdRoute`). */
export async function showResults({ raw = rawRunDetail(), routes = {}, llm = META_DOCKER.llm, run = FINISHED_RUN,
  beforeRender }: {
  raw?: RawRun; routes?: FakeRoutes; llm?: Meta["llm"]; run?: ShownRun; beforeRender?: () => void;
} = {}) {
  const { calls } = fakeFetch({ [`GET /api/runs/${RUN_ID}`]: { status: 200, json: raw }, ...routes });
  beforeRender?.();
  const onOpenRerun = vi.fn<(draft: RerunDraft) => void>();
  const user = userEvent.setup();
  const view = render(<ResultsScreen run={run} missionName="Demo" llm={llm} chatMaxChars={2000}
    onBackToSheet={vi.fn()} onOpenRerun={onOpenRerun} />);
  await screen.findByRole("tab", { name: "Overview" });
  return { calls, posts: () => calls.filter((call) => call.method === "POST"), onOpenRerun, user, ...view };
}

/** The one status region the results screen has for its outcome and its follow-ups: the first, under the heading. */
export const spokenText = (): string => screen.getAllByRole("status")[0]?.textContent ?? "";
export const outcomeHeading = (): HTMLElement => screen.getByRole("heading", { level: 2, name: HEADING });
export const optionsPanel = (): HTMLElement => screen.getByRole("region", { name: "Options" });
export const followUps = (): HTMLElement => screen.getByRole("list", { name: "Follow-ups" });
export const chip = (name: string): HTMLElement => within(followUps()).getByRole("button", { name });
