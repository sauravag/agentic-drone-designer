import { act, renderHook } from "@testing-library/react";
import { expect, test, vi } from "vitest";

import type { ActiveJob } from "../api/types";
import type { MissionScope } from "../mission/missionScope";
import { initMission } from "../mission/missionState";
import type { EndedRun } from "../progress/RunScreen";
import { initProgress } from "../progress/progressState";
import { buildSheetModel } from "../sheet/sheetModel";
import { RUN_PAGE, SCHEMA } from "../test/fixtures";
import {
  composerLockedReason,
  DESIGNING_COMPOSER_REASON,
  DESIGNING_SHEET_REASON,
  ENDED_COMPOSER_REASON,
  ENDED_SHEET_REASON,
  jobToResume,
  RESUMED_SHEET_REASON,
  sheetReadOnlyReason,
  type Moment,
  type RunMomentInput,
  useRunMoment,
} from "./useRunMoment";

const job = (job_id: string, state: ActiveJob["state"]): ActiveJob => ({ job_id, state, run_id: null, mission_name: job_id });
const signal = new AbortController().signal;
const SETUP: Moment = { kind: "setup" };
const STARTED: Moment = { kind: "designing", jobId: "j1", missionName: "A", signal, isResumed: false };
const RESUMED: Moment = { ...STARTED, isResumed: true };
const ENDED_RUN: EndedRun = {
  outcome: { kind: "lost", jobId: "j1", runId: null, message: "gone" },
  progress: initProgress("j1"),
  shouldTakeFocus: false,
};
const ENDED: Moment = { kind: "ended", ended: ENDED_RUN, missionName: "A" };

test("auto-resume prefers the running job, then the first queued one", () => {
  expect(jobToResume([job("q1", "queued"), job("r1", "running"), job("q2", "queued")])?.job_id).toBe("r1");
  expect(jobToResume([job("q1", "queued"), job("q2", "queued")])?.job_id).toBe("q1");
  expect(jobToResume([])).toBeNull();
});

test("the composer is locked while designing and once ended, with the moment's reason", () => {
  expect(composerLockedReason(SETUP)).toBeNull();
  expect(composerLockedReason(STARTED)).toBe(DESIGNING_COMPOSER_REASON);
  expect(composerLockedReason(RESUMED)).toBe(DESIGNING_COMPOSER_REASON);
  expect(composerLockedReason(ENDED)).toBe(ENDED_COMPOSER_REASON);
});

test("the sheet is read-only while designing, resumed or ended, with the moment's reason", () => {
  expect(sheetReadOnlyReason(SETUP)).toBeNull();
  expect(sheetReadOnlyReason(STARTED)).toBe(DESIGNING_SHEET_REASON);
  expect(sheetReadOnlyReason(RESUMED)).toBe(RESUMED_SHEET_REASON);
  expect(sheetReadOnlyReason(ENDED)).toBe(ENDED_SHEET_REASON);
});

test("the copy is the plan's, word for word", () => {
  expect(ENDED_COMPOSER_REASON).toBe(
    "This design has ended. Back to the mission sheet to change it, or New design to start over.");
  expect(RESUMED_SHEET_REASON).toBe("This view follows a run started earlier; the sheet holds your current draft.");
  expect(ENDED_SHEET_REASON).toBe("Read-only while this run's outcome is shown. Back to the mission sheet to edit it.");
});

/** A scope that records each renewal, so a test can see the signal it replaced was aborted. */
function stubScope(): MissionScope & { current: () => AbortSignal } {
  let controller = new AbortController();
  return {
    signal: () => controller.signal,
    renew: () => {
      controller.abort();
      controller = new AbortController();
      return controller.signal;
    },
    current: () => controller.signal,
  };
}

function stubInput(scope: MissionScope): RunMomentInput {
  return {
    state: initMission(SCHEMA),
    dispatch: vi.fn(),
    depth: null,
    model: buildSheetModel(SCHEMA),
    gate: { sheetErrors: new Map(), assumptionErrors: new Map(), kitErrors: new Map(), blocker: null,
      showFirstProblem: () => false },
    scope,
    activeJobs: { jobs: [], isLoaded: false, error: null, refresh: vi.fn() },
    history: { items: RUN_PAGE.items, error: null, hasMore: false, total: RUN_PAGE.total, isLoadingMore: false,
      loadMoreError: null, refresh: vi.fn(), loadMore: vi.fn() },
  };
}

test("openRun renews the scope and shows the run", () => {
  const scope = stubScope();
  const before = scope.current();
  const { result } = renderHook(() => useRunMoment(stubInput(scope)));
  const coast = RUN_PAGE.items[0]!;

  act(() => result.current.openRun(coast));

  expect(before.aborted).toBe(true);
  const { moment } = result.current;
  expect(moment.kind).toBe("ended");
  if (moment.kind !== "ended") return;
  expect(moment.missionName).toBe("Coast watch");
  expect(moment.ended).toEqual({
    outcome: { kind: "finished", jobId: null, runId: coast.run_id, status: "converged", statusLabel: "Works",
      message: null, elapsedS: null },
    progress: null,
    shouldTakeFocus: false,
  });
  expect(result.current.sheetCollapsed).toBe(true);
});

test("openRun ignores a running row", () => {
  const scope = stubScope();
  const before = scope.current();
  const { result } = renderHook(() => useRunMoment(stubInput(scope)));

  act(() => result.current.openRun({ ...RUN_PAGE.items[0]!, status: "running" }));

  expect(before.aborted).toBe(false);
  expect(result.current.moment).toEqual({ kind: "setup" });
  expect(result.current.sheetCollapsed).toBe(false);
});

test("openRun while a design is streaming ends the moment and aborts the stream, so a late end can't bring it back", () => {
  const scope = stubScope();
  const { result } = renderHook(() => useRunMoment(stubInput(scope)));
  act(() => result.current.onWatch(job("j1", "running")));
  const { moment: designing } = result.current;
  expect(designing.kind).toBe("designing");
  if (designing.kind !== "designing") return;
  expect(designing.signal.aborted).toBe(false);

  act(() => result.current.openRun(RUN_PAGE.items[0]!));

  expect(designing.signal.aborted).toBe(true);
  expect(result.current.moment.kind).toBe("ended");

  // The old stream's end arrives late: the opened run stays.
  act(() => result.current.onEnded(ENDED_RUN));
  const { moment } = result.current;
  expect(moment.kind).toBe("ended");
  if (moment.kind !== "ended") return;
  expect(moment.ended.outcome).toMatchObject({ jobId: null, runId: RUN_PAGE.items[0]!.run_id });
});
