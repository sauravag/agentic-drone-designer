/**
 * One re-run from its draft to its start: the sheet's own state, the review and the run of exactly what was reviewed,
 * and what the server had against either. It lives as long as the re-run is on screen: leaving drops the edits and
 * aborts what is in flight.
 */
import { useReducer } from "react";

import { BAD_RESPONSE_MESSAGE, type ReadableFailure } from "../api/client";
import * as rerunClient from "../api/rerunClient";
import type { RerunDraft, RunDepth } from "../api/types";
import { failureText, useOneRequest } from "../api/useOneRequest";
import type { MissionScope } from "../mission/missionScope";
import { CHANGED_SINCE_REVIEW, notStartedText, REVIEWING_TEXT, STARTING_TEXT } from "./rerunCopy";
import { initRerun, rerunReducer, type RerunAction, type RerunState } from "./rerunState";
import { followProblems, placeProblems, type ProblemFields, type ServerProblem } from "./serverProblems";

/** What the user does to the sheet; an answer is applied here, by the request that got it. */
export type RerunEdit = Exclude<RerunAction, { type: "reviewed" }>;

interface Held {
  rerun: RerunState;
  problems: readonly ServerProblem[];
  /** The last refusal, or why a review went; null when there is nothing to say. */
  notice: ReadableFailure | null;
}

type HeldAction =
  /** `wasAsked`: a review of the sheet before the edit was on its way. */
  | { type: "edit"; edit: RerunEdit; wasAsked: boolean }
  /** Something is being typed while the review is on its way. */
  | { type: "interrupted" }
  | { type: "asked" }
  | { type: "reviewed"; action: Extract<RerunAction, { type: "reviewed" }> }
  | { type: "refused"; notice: ReadableFailure; problems: readonly ServerProblem[] };

const REVIEW_IS_OLD: ReadableFailure = { message: CHANGED_SINCE_REVIEW, details: [] };

function noticeAfter(held: Held, edit: RerunEdit, wasAsked: boolean): ReadableFailure | null {
  if (edit.type === "editValues") return null;
  // It stands through further edits, until the review is asked for again.
  return wasAsked || held.rerun.review !== null || held.notice === REVIEW_IS_OLD ? REVIEW_IS_OLD : null;
}

function heldReducer(held: Held, action: HeldAction): Held {
  switch (action.type) {
    case "edit": {
      const rerun = rerunReducer(held.rerun, action.edit);
      if (rerun === held.rerun) return held;
      return { rerun, problems: followProblems(held.problems, held.rerun, rerun),
        notice: noticeAfter(held, action.edit, action.wasAsked) };
    }
    case "interrupted":
      return { ...held, notice: REVIEW_IS_OLD };
    case "asked":
      return { ...held, notice: null };
    case "reviewed":
      return { rerun: rerunReducer(held.rerun, action.action), problems: [], notice: null };
    case "refused":
      return { ...held, notice: action.notice, problems: action.problems };
  }
}

export interface RerunInput {
  draft: RerunDraft;
  defaultDepth: RunDepth | null;
  fields: ProblemFields;
  scope: MissionScope;
  /** The server took the re-run; `signal` is the scope's, for its stream. */
  onStarted: (jobId: string, signal: AbortSignal) => void;
  /** The re-run was left while it was starting: the server may have taken it. */
  onLeftStarting: () => void;
  /** The server refused with problems, some of which are now marked on the sheet. */
  onProblems: () => void;
}

export interface Rerun {
  state: RerunState;
  problems: readonly ServerProblem[];
  notice: ReadableFailure | null;
  isReviewing: boolean;
  isStarting: boolean;
  /** What the screen's status region says. */
  spoken: string;
  edit: (edit: RerunEdit) => void;
  /** Call as soon as something is typed: a box keeps its text until it is left, and a review would not have it. */
  onTyping: () => void;
  review: () => void;
  /** Runs what was reviewed. The screen offers it only when the depth can run here. */
  start: () => void;
}

export function useRerun(input: RerunInput): Rerun {
  const { draft, defaultDepth, fields, scope, onStarted, onLeftStarting, onProblems } = input;
  const reviewing = useOneRequest();
  const starting = useOneRequest();
  const [{ rerun, problems, notice }, dispatch] = useReducer(heldReducer, null, (): Held => {
    const state = initRerun(draft, defaultDepth);
    return { rerun: state, problems: placeProblems(draft.problems, fields, state), notice: null };
  });

  const refuse = ({ details }: ReadableFailure, words: string): void => {
    dispatch({ type: "refused", notice: { message: words, details },
      problems: placeProblems(details, fields, rerun) });
    if (details.length > 0) onProblems();
  };

  const edit = (change: RerunEdit): void => {
    // Its answer would be about another sheet.
    const wasAsked = reviewing.pending && rerunReducer(rerun, change) !== rerun;
    if (wasAsked) reviewing.cancel();
    dispatch({ type: "edit", edit: change, wasAsked });
  };

  const onTyping = (): void => {
    if (!reviewing.pending) return;
    reviewing.cancel();
    dispatch({ type: "interrupted" });
  };

  const review = (): void => {
    if (reviewing.pending) return;
    const { values: requirements, assumptions: design_assumptions, knobs, kit } = rerun;
    dispatch({ type: "asked" });
    reviewing.run(
      (signal) => rerunClient.reviewRerun(draft, { requirements, design_assumptions, knobs, kit }, signal),
      (answer) => { dispatch({ type: "reviewed", action: { type: "reviewed", review: answer, sent: rerun } }); },
      { onFailed: (failure) => { refuse(failure, failure.message); } });
  };

  const start = (): void => {
    const { review: reviewed, depth } = rerun;
    if (starting.pending || reviewed === null) return;
    const signal = scope.signal();
    const refuseStart = (failure: ReadableFailure): void => { refuse(failure, notStartedText(failure.message)); };
    dispatch({ type: "asked" });
    starting.run((own) => rerunClient.startRerun(draft, reviewed, depth, own),
      ({ job_id: jobId }) => {
        if (jobId === null) refuseStart({ message: BAD_RESPONSE_MESSAGE, details: [] });
        else onStarted(jobId, signal);
      },
      { onFailed: refuseStart, onCancelled: onLeftStarting });
  };

  const spoken = reviewing.pending ? REVIEWING_TEXT : starting.pending ? STARTING_TEXT
    : notice === null ? "" : failureText(notice);
  return { state: rerun, problems, notice, isReviewing: reviewing.pending, isStarting: starting.pending, spoken,
    edit, onTyping, review, start };
}
