import { expect, test } from "vitest";

import type { ActiveJob } from "../api/types";
import type { EndedRun } from "../progress/RunScreen";
import { initProgress } from "../progress/progressState";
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
