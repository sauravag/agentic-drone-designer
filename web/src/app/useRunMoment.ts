/**
 * The shell's moments (setup, designing, ended, rerun) and every move between them: Design aircraft, Watch, auto-resume
 * after a reload, the run's outcome, opening an earlier run, editing and re-running it, Back to the mission sheet and
 * New design. Each move that
 * opens a stream renews the mission scope, and the stream is given the signal that renew returned, so no late event
 * reaches another mission.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import type { Dispatch } from "react";

import type { ActiveJob, FieldValue, KitFormSchema, RerunDraft, RunDepth, RunListItem } from "../api/types";
import type { MissionScope } from "../mission/missionScope";
import type { MissionAction, MissionState } from "../mission/missionState";
import { assumptionsAtDefault, buildRunRequest, fieldsSetCount, kitAtDefault } from "../mission/selectors";
import type { EndedRun, ShownRun } from "../progress/RunScreen";
import type { RunHistory } from "../rail/useRunHistory";
import { outcomeOfListedRun } from "../run/runOutcome";
import type { ActiveJobs } from "../run/useActiveJobs";
import type { DesignGate } from "../run/useDesignGate";
import { useStartRun } from "../run/useStartRun";
import { focusFieldById } from "../run/focusField";
import { fieldInputId, MISSION_NAME_KEY, type SheetModel } from "../sheet/sheetModel";
import { splitFieldErrors, type ServerFieldErrors } from "./serverFieldErrors";
import { useServerKitErrors } from "./useServerKitErrors";

/** A running design has no chat yet, so the designing moment locks both inputs. */
export const DESIGNING_COMPOSER_REASON =
  "A design is running; ask about it once it finishes. New design starts over.";
export const DESIGNING_SHEET_REASON = "Read-only while the design runs. New design starts over.";
export const ENDED_COMPOSER_REASON =
  "This design has ended. Back to the mission sheet to change it, or New design to start over.";
export const RESUMED_SHEET_REASON = "This view follows a run started earlier; the sheet holds your current draft.";
export const RERUN_SHEET_REASON = "This view follows a re-run; the sheet holds your current draft.";
export const REVIEW_SHEET_REASON = "Read-only while you review. Edit the values to change them.";
export const ENDED_SHEET_REASON = "Read-only while this run's outcome is shown. Back to the mission sheet to edit it.";

export type Moment =
  | { kind: "setup" }
  | { kind: "designing"; jobId: string; missionName: string; signal: AbortSignal; isResumed: boolean;
    /** A re-run started here: the sheet shows the mission draft, not what is being designed. */
    isRerun?: true }
  /**
   * `missionName` is the designing moment's, so a resumed run keeps its own name once it ends; for a run opened from
   * history it is the row's. An opened run has no job and no progress.
   */
  | { kind: "ended"; ended: ShownRun; missionName: string }
  /** The run on screen is being edited, or its change reviewed; `run` is what Cancel goes back to. */
  | { kind: "rerun"; run: ShownRun; missionName: string; draft: RerunDraft };

const SETUP: Moment = { kind: "setup" };
const NO_SERVER_ERRORS: ServerFieldErrors = new Map();

export function missionNameOf(values: Record<string, FieldValue>): string {
  const name = values[MISSION_NAME_KEY];
  return typeof name === "string" ? name : "";
}

/** The job a reloaded page reopens: the running one, else the first queued; null when there is none. */
export function jobToResume(jobs: readonly ActiveJob[]): ActiveJob | null {
  return jobs.find((job) => job.state === "running") ?? jobs.find((job) => job.state === "queued") ?? null;
}

export function composerLockedReason(moment: Moment): string | null {
  if (moment.kind === "designing") return DESIGNING_COMPOSER_REASON;
  if (moment.kind === "ended") return ENDED_COMPOSER_REASON;
  return null;
}

/** Why the sheet on screen is not what is being designed, or null when it is (or nothing is). */
export function otherSheetReason(moment: Moment): string | null {
  if (moment.kind !== "designing") return null;
  if (moment.isRerun === true) return RERUN_SHEET_REASON;
  return moment.isResumed ? RESUMED_SHEET_REASON : null;
}

/** `hasReview` is true while a re-run's review shows. */
export function sheetReadOnlyReason(moment: Moment, hasReview = false): string | null {
  if (moment.kind === "designing") return otherSheetReason(moment) ?? DESIGNING_SHEET_REASON;
  if (moment.kind === "rerun") return hasReview ? REVIEW_SHEET_REASON : null;
  if (moment.kind === "ended") return ENDED_SHEET_REASON;
  return null;
}

/** No timed polling: the running list and history refresh when the tab comes back into view. */
function useRefreshOnVisible(refreshJobs: () => void, refreshHistory: () => void): void {
  useEffect(() => {
    const onChange = (): void => {
      if (document.visibilityState !== "visible") return;
      refreshJobs();
      refreshHistory();
    };
    document.addEventListener("visibilitychange", onChange);
    return () => document.removeEventListener("visibilitychange", onChange);
  }, [refreshJobs, refreshHistory]);
}

interface AutoResumeInput {
  activeJobs: ActiveJobs;
  /** True while the page is still as it loaded: setup, an empty thread, nothing set and no design starting. */
  isUntouched: boolean;
  watch: (job: ActiveJob) => void;
}

/** Once per page load, on the first answer from GET /api/jobs: an untouched page opens the unfinished run. */
function useAutoResume({ activeJobs, isUntouched, watch }: AutoResumeInput): void {
  const hasTried = useRef(false);
  const { isLoaded, jobs } = activeJobs;
  useEffect(() => {
    if (!isLoaded || hasTried.current) return;
    hasTried.current = true;
    const job = jobToResume(jobs);
    if (isUntouched && job !== null) watch(job);
  }, [isLoaded, jobs, isUntouched, watch]);
}

export interface RunMomentInput {
  state: MissionState;
  dispatch: Dispatch<MissionAction>;
  depth: RunDepth | null;
  model: SheetModel;
  gate: DesignGate;
  scope: MissionScope;
  activeJobs: ActiveJobs;
  history: RunHistory;
  /** The laser kit's form, to find the setting a server error names; left out, or null, when the schema has none. */
  kitForm?: KitFormSchema | null;
}

/** The collapsible sheet, and the presses that must open it before they can move focus into it. */
function useSheetCollapse(showFirstProblem: () => boolean, model: SheetModel) {
  const [sheetCollapsed, setSheetCollapsed] = useState(false);
  // What moves the focus, once the sheet has expanded and its fields are on the page and editable.
  const [pendingFocus, setPendingFocus] = useState<(() => void) | null>(null);

  useEffect(() => {
    if (pendingFocus === null || sheetCollapsed) return;
    setPendingFocus(null);
    pendingFocus();
  }, [pendingFocus, sheetCollapsed]);

  /** Opens the sheet and, once that has rendered, moves the focus into it. */
  const openSheetAt = useCallback((focus: () => void): void => {
    setSheetCollapsed(false);
    setPendingFocus(() => focus);
  }, []);

  /** Moves the focus to a field, first opening the sheet if the field is not on the page. */
  const showOnSheet = useCallback((focus: () => boolean): void => {
    if (!focus()) openSheetAt(focus);
  }, [openSheetAt]);

  const onBlocked = useCallback((): void => showOnSheet(showFirstProblem), [showOnSheet, showFirstProblem]);

  const openAtFirstField = useCallback((): void => openSheetAt(() => {
    const firstKey = model.sections[0]?.fields[0]?.key;
    if (firstKey !== undefined) focusFieldById(fieldInputId(firstKey));
  }), [openSheetAt, model]);

  const toggleSheet = useCallback((): void => setSheetCollapsed((collapsed) => !collapsed), []);
  const expandSheet = useCallback((): void => setSheetCollapsed(false), []);
  return { sheetCollapsed, setSheetCollapsed, onBlocked, toggleSheet, expandSheet, openAtFirstField, openSheetAt,
    showOnSheet };
}

export function useRunMoment(input: RunMomentInput) {
  const { state, dispatch, depth, model, gate, scope, activeJobs, history, kitForm = null } = input;
  const run = useStartRun();
  const [moment, setMoment] = useState<Moment>(SETUP);
  // For the callbacks that a request holds on to: the moment on screen when it answers.
  const momentNow = useRef(moment);
  momentNow.current = moment;
  const [serverErrors, setServerErrors] = useState<ServerFieldErrors>(NO_SERVER_ERRORS);
  const kitErrors = useServerKitErrors(state.kit);
  const sheet = useSheetCollapse(gate.showFirstProblem, model);
  const { setSheetCollapsed, openAtFirstField } = sheet;
  const { refresh: refreshJobs } = activeJobs;
  const { refresh: refreshHistory } = history;

  const designing = useCallback((jobId: string, missionName: string, signal: AbortSignal, isResumed: boolean) => {
    setMoment({ kind: "designing", jobId, missionName, signal, isResumed });
    setSheetCollapsed(true);
  }, [setSheetCollapsed]);

  // Watch and auto-resume: the stream gets a fresh scope, so the run (or start) shown before is no longer applied.
  const onWatch = useCallback((job: ActiveJob): void => {
    designing(job.job_id, job.mission_name, scope.renew(), true);
  }, [designing, scope]);

  const clearServerErrors = (): void => {
    setServerErrors(NO_SERVER_ERRORS);
    kitErrors.clear();
  };

  // An edit of the assumptions or the kit alone adds no thread entry, so each is checked on its own. A design that is
  // starting counts as touched: resuming would renew the scope and abort its accepted POST.
  const isUntouched = moment.kind === "setup" && state.thread.length === 0 && fieldsSetCount(state) === 0
    && assumptionsAtDefault(state) && kitAtDefault(state) && !run.busy && !run.isStarting();
  useAutoResume({ activeJobs, isUntouched, watch: onWatch });
  useRefreshOnVisible(refreshJobs, refreshHistory);

  const onStart = async (): Promise<void> => {
    if (depth === null) return; // the gate blocks Design without a depth; this keeps the type honest
    // A press that re-enters before React re-renders must not renew the scope: that would abort the accepted POST.
    if (run.isStarting()) return;
    const body = buildRunRequest(state, depth);
    const missionName = missionNameOf(state.values);
    clearServerErrors();
    // The start's own signal: it travels into the designing moment and becomes the stream's.
    const signal = scope.renew();
    const outcome = await run.start(body, signal);
    if (signal.aborted) {
      // Watch or New design cut this start off, but the server may already have accepted it: list it under Running
      // now (the refresh New design made may have run before the server had the job).
      refreshJobs();
      return;
    }
    if (outcome.kind === "started") {
      designing(outcome.jobId, missionName, signal, false);
      refreshJobs();
    } else if (outcome.kind === "clarification") {
      dispatch({ type: "agentMessage", text: outcome.text });
    } else {
      // Every field error is listed in the thread; those that name a sheet field or a part of the kit
      // are also marked there.
      const { onFields } = splitFieldErrors(outcome.details, model, body.requirements);
      const onKitCount = kitForm === null || state.kit === null ? 0
        : kitErrors.show(outcome.details, kitForm, state.kit);
      setServerErrors(onFields);
      if (onFields.size > 0 || onKitCount > 0) setSheetCollapsed(false);
      dispatch({ type: "error", message: outcome.message, details: outcome.details });
    }
  };

  const onEnded = useCallback((ended: EndedRun): void => {
    // Only the run on screen ends the moment; the sheet stays collapsed and locked until Back.
    setMoment((current) => (current.kind === "designing" && current.jobId === ended.outcome.jobId
      ? { kind: "ended", ended, missionName: current.missionName }
      : current));
    refreshHistory();
    refreshJobs();
  }, [refreshHistory, refreshJobs]);

  // Opening an earlier run stops watching a stream (and, as Watch does, cancels a draft's parse still in flight). A
  // running row is not opened: its job is under Running now, with Watch.
  const openRun = useCallback((listed: RunListItem): void => {
    const outcome = outcomeOfListedRun(listed);
    if (outcome === null) return;
    scope.renew();
    const ended: ShownRun = { outcome, progress: null, shouldTakeFocus: false };
    setMoment({ kind: "ended", ended, missionName: listed.mission_name });
    setSheetCollapsed(true);
  }, [scope, setSheetCollapsed]);

  // Editing a run renews the scope as opening one does: a parse of the mission draft must not land behind it.
  const openRerun = useCallback((draft: RerunDraft): void => {
    const now = momentNow.current;
    if (now.kind !== "ended") return;
    scope.renew();
    setMoment({ kind: "rerun", run: now.ended, missionName: now.missionName, draft });
    setSheetCollapsed(false);
  }, [scope, setSheetCollapsed]);

  // Its button goes with the screen, so the results heading takes the focus.
  const cancelRerun = useCallback((): void => {
    const now = momentNow.current;
    if (now.kind !== "rerun") return;
    setMoment({ kind: "ended", ended: { ...now.run, shouldTakeFocus: true }, missionName: now.missionName });
    setSheetCollapsed(true);
  }, [setSheetCollapsed]);

  /** `signal` is the scope's when the re-run was sent: it becomes the stream's. */
  const rerunStarted = useCallback((jobId: string, signal: AbortSignal): void => {
    const now = momentNow.current;
    if (now.kind !== "rerun") return;
    setMoment({ kind: "designing", jobId, missionName: now.missionName, signal, isResumed: false, isRerun: true });
    setSheetCollapsed(true);
    refreshJobs();
  }, [setSheetCollapsed, refreshJobs]);

  // The Back button unmounts with the panel, so focus moves into the sheet it opens, never to <body>.
  const backToSheet = useCallback((): void => {
    setMoment(SETUP);
    openAtFirstField();
  }, [openAtFirstField]);

  const newDesign = (): void => {
    // Stops watching and cancels a parse, preview or start still in flight; their late answers are dropped. A run
    // the server has accepted keeps going there and is listed under Running now.
    scope.renew();
    dispatch({ type: "newDesign" });
    setMoment(SETUP);
    setSheetCollapsed(false);
    clearServerErrors();
    refreshHistory();
    refreshJobs();
  };

  return {
    busy: run.busy, moment, serverErrors, serverKitErrors: kitErrors.errors,
    sheetCollapsed: sheet.sheetCollapsed, onBlocked: sheet.onBlocked,
    toggleSheet: sheet.toggleSheet, expandSheet: sheet.expandSheet, openSheetAt: sheet.openSheetAt,
    showOnSheet: sheet.showOnSheet,
    onStart, newDesign, onWatch, onEnded, openRun, backToSheet, openRerun, cancelRerun, rerunStarted,
  };
}

export type RunMoment = ReturnType<typeof useRunMoment>;
