/** What a re-run posts: the whole sheet for the review, and the review's own change and kit to run. */
import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import type { RerunBody, RerunDraft, ReviewBody } from "../api/types";
import { fakeFetch, type FakeRoutes } from "../test/fakeFetch";
import { MANUAL_DRAFT, RERUN_DRAFT } from "../test/fixtures";
import { useRerun } from "./useRerun";

const UNRECORDED: RerunDraft = { ...MANUAL_DRAFT, depth: { recorded: null, text: "Not recorded.", problem: null } };
const RUN = `/api/runs/${RERUN_DRAFT.run_id}/rerun`;
const REVIEW = RERUN_DRAFT.review!;
const signal = new AbortController().signal;

afterEach(() => { vi.unstubAllGlobals(); });

function setUp(draft: RerunDraft, routes: FakeRoutes = {}) {
  const { calls } = fakeFetch({ [`POST ${RUN}/review`]: { status: 200, json: REVIEW },
    [`POST ${RUN}`]: { status: 202, json: { job_id: "j1", clarification: null } }, ...routes });
  const onStarted = vi.fn();
  const { result } = renderHook(() => useRerun({ draft, defaultDepth: "full", scope: { signal: () => signal,
    renew: () => signal }, fields: { values: [], assumptions: [], knobs: [], kitForm: null }, onStarted,
    onLeftStarting: vi.fn(), onProblems: vi.fn() }));
  const bodyTo = (path: string): unknown => calls.find((call) => call.path === path)?.body;
  return { calls, result, onStarted, bodyTo };
}

test("the review gets the whole sheet as it stands, blanks, knobs and the proposal included", async () => {
  const { result, bodyTo } = setUp(RERUN_DRAFT);
  act(() => { result.current.edit({ type: "edit", changes: { endurance_hours: null } }); });
  act(() => { result.current.review(); });
  await waitFor(() => expect(result.current.state.review).toEqual(REVIEW));
  expect(bodyTo(`${RUN}/review`)).toEqual({ source: "chat", original: RERUN_DRAFT.change, kit: RERUN_DRAFT.sheet.kit,
    knobs: { aspect_ratio: 14 }, design_assumptions: RERUN_DRAFT.sheet.design_assumptions,
    requirements: { ...RERUN_DRAFT.sheet.requirements, endurance_hours: null } } satisfies ReviewBody);
});

test("what runs is the review's change and kit, not the draft's, and no depth the run records itself", async () => {
  const reviewed = { ...REVIEW, change: { ...REVIEW.change, label: "As reviewed" },
    kit: { ...REVIEW.kit!, rods: "3" } };
  const { result, bodyTo, onStarted } = setUp({ ...RERUN_DRAFT, review: reviewed });
  act(() => { result.current.start(); });
  await waitFor(() => expect(onStarted).toHaveBeenCalledWith("j1", signal));
  expect(bodyTo(RUN)).toEqual({ source: "chat", change: reviewed.change, kit: reviewed.kit } satisfies RerunBody);
});

test("a run that records no depth sends the chosen one", async () => {
  const { result, bodyTo } = setUp({ ...UNRECORDED, review: REVIEW });
  act(() => { result.current.start(); });
  await waitFor(() => expect(bodyTo(RUN)).toMatchObject({ depth: "full" }));
});

test("nothing runs without a review, nor after an edit of a reviewed sheet", () => {
  const unreviewed = setUp(MANUAL_DRAFT);
  act(() => { unreviewed.result.current.start(); });
  expect(unreviewed.calls).toEqual([]);
  const edited = setUp(RERUN_DRAFT);
  act(() => { edited.result.current.edit({ type: "edit", changes: { endurance_hours: 4 } }); });
  act(() => { edited.result.current.start(); });
  expect(edited.calls).toEqual([]);
});
