/** Shared set-up for the re-run's Shell tests: the opened run "Coast watch" with its draft, review and start routes. */
import { screen, waitFor, within } from "@testing-library/react";
import { expect } from "vitest";

import type { Meta } from "../api/types";
import type { FakeCall, FakeRoute, FakeRoutes } from "./fakeFetch";
import type { ControlledSse } from "./fakeStream";
import { META_DOCKER, RAW_RUN_DETAIL, rawManualDraft, rawRerunDraft, RUN_PAGE, SCHEMA } from "./fixtures";
import { COAST_ID, EVENTS_J1, finishedHeading, HISTORY_PATH, renderShell, sheet } from "./shellHarness";

export const DRAFT = `/api/runs/${COAST_ID}/rerun/draft`;
export const REVIEW = `/api/runs/${COAST_ID}/rerun/review`;
export const RERUN = `/api/runs/${COAST_ID}/rerun`;
export const EDIT_HEADING = "Edit and re-run: Coast watch";
/** Of the fixture's run, whose review the proposal's draft holds. */
export const CAPTION = rawRerunDraft().review.caption as string;

export const refusal = (status: number, message: string, field_errors: string[] = []): FakeRoute =>
  ({ status, json: { error: "invalid", message, field_errors } });

/** What the server answers for a sheet with another endurance: its change, not the page's words. */
export function reviewAnswer(endurance = 3) {
  const { review } = rawRerunDraft();
  return { ...review, rows: { ...review.rows, rows: [["Endurance (h)", "2", String(endurance)]] },
    change: { ...review.change, label: `Endurance (h) 2 → ${endurance}`,
      requirements: { ...review.change.requirements, endurance_hours: endurance },
      knobs: { ...review.change.knobs, aspect_ratio: null } } };
}

/** Answers by the draft's source, so one route serves an edit and a proposal. */
export function rerunRoutes(sse: ControlledSse | null = null, routes: FakeRoutes = {}): FakeRoutes {
  return {
    [`GET /api/runs/${COAST_ID}`]: { status: 200, json: { ...RAW_RUN_DETAIL, run_id: COAST_ID } },
    [`POST ${DRAFT}`]: (body) => ({ status: 200,
      json: (body as { source: string }).source === "manual" ? rawManualDraft()
        : { ...rawRerunDraft(), source: (body as { source: string }).source } }),
    [`POST ${REVIEW}`]: { status: 200, json: reviewAnswer() },
    [`POST ${RERUN}`]: { status: 202, json: { job_id: "j1", clarification: null } },
    ...(sse === null ? {} : { [`GET ${EVENTS_J1}`]: { response: () => sse.response() } }),
    ...routes,
  };
}

const BAY_ID = "20261217T120000Z-bay";
const bay = rawManualDraft();
const bayRequirements = { ...bay.run.requirements, mission_name: "Bay patrol", endurance_hours: 2.5 };
/** A second finished run, "Bay patrol", with its own values. */
export const BAY_ROUTES: FakeRoutes = {
  [`GET ${HISTORY_PATH}`]: { status: 200, json: { ...RUN_PAGE,
    items: [RUN_PAGE.items[0]!, { ...RUN_PAGE.items[0]!, run_id: BAY_ID, mission_name: "Bay patrol" }] } },
  [`GET /api/runs/${BAY_ID}`]: { status: 200, json: { ...RAW_RUN_DETAIL, run_id: BAY_ID } },
  [`POST /api/runs/${BAY_ID}/rerun/draft`]: { status: 200, json: { ...bay, run_id: BAY_ID,
    run: { ...bay.run, requirements: bayRequirements }, sheet: { ...bay.sheet, requirements: bayRequirements } } },
};

export const heading = (name: string): Promise<HTMLElement> => screen.findByRole("heading", { level: 2, name });
/** The re-run screen's own column, without the sheet. */
export const main = () => within(screen.getByRole("main"));
export const mainButton = (name: string): HTMLElement => main().getByRole("button", { name });
export const sheetReview = (): HTMLElement => within(sheet()).getByRole("button", { name: "Review changes" });
/** The page's one status region; it throws when there are two. */
export const said = (): string => screen.getByRole("status").textContent ?? "";
export const postsTo = (calls: readonly FakeCall[], path: string): FakeCall[] =>
  calls.filter((call) => call.method === "POST" && call.path === path);
export const markOf = (label: string): string =>
  within(sheet()).getByLabelText(label, { selector: "input, select, textarea" })
    .closest(".sheet-row")!.querySelector(".sheet-origin")!.textContent!;

/** The Shell on Coast watch's results. */
export async function openResults(routes: FakeRoutes = rerunRoutes(), meta: Meta = META_DOCKER, schema = SCHEMA) {
  const view = renderShell(meta, routes, schema);
  await view.user.click(await screen.findByRole("button", { name: /Coast watch/ }));
  await finishedHeading();
  await screen.findByRole("button", { name: "Edit and re-run" });
  return view;
}

/** The Shell on Coast watch's re-run, at its edit step. */
export async function openEdit(routes: FakeRoutes = rerunRoutes(), meta: Meta = META_DOCKER, schema = SCHEMA) {
  const view = await openResults(routes, meta, schema);
  await view.user.click(screen.getByRole("button", { name: "Edit and re-run" }));
  await waitFor(() => expect(screen.getByRole("heading", { level: 2, name: EDIT_HEADING })).toHaveFocus());
  return view;
}
