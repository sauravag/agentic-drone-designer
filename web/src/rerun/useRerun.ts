/**
 * One re-run from its draft to its start: the sheet's own state, the review and the run of exactly what was reviewed,
 * and what the server had against either. It lives as long as the re-run is on screen: leaving drops the edits, aborts
 * a review in flight and leaves a start to settle by itself.
 */
import { useReducer } from "react";

import type { ReadableFailure } from "../api/client";
import * as rerunClient from "../api/rerunClient";
import type { RerunDraft, RunDepth } from "../api/types";
import { failureText, useOneRequest } from "../api/useOneRequest";
import type { MissionScope } from "../mission/missionScope";
import { useStartRun } from "../run/useStartRun";
import { CHANGED_SINCE_REVIEW, notStartedText, REVIEWING_TEXT, STARTING_TEXT } from "./rerunCopy";
import { initRerun, rerunReducer, type RerunAction, type RerunState } from "./rerunState";
import { followProblems, placeProblems, type ProblemFields, type ServerProblem } from "./serverProblems";

/** What the user does to the sheet; an answer is applied here, by the request that got it. */
export type RerunEdit = Exclude<RerunAction, { type: "reviewed" }>;

export interface Notice extends ReadableFailure {
  /** The server refused; else the page only says why a review went. */
  isRefusal: boolean;
}

interface Held {
  rerun: RerunState;
  problems: readonly ServerProblem[];
  /** The last refusal, or why a review went; null when there is nothing to say. */
  notice: Notice | null;
}

type HeldAction =
  /** `wasAsked`: a review of the sheet before the edit was on its way. */
  | { type: "edit"; edit: RerunEdit; wasAsked: boolean }
  /** Something is being typed while the review is on its way. */
  | { type: "interrupted" }
  | { type: "asked" }
  | { type: "reviewed"; action: Extract<RerunAction, { type: "reviewed" }> }
  | { type: "refused"; notice: Notice; problems: readonly ServerProblem[] };

const REVIEW_IS_OLD: Notice = { message: CHANGED_SINCE_REVIEW, details: [], isRefusal: false };

function noticeAfter(held: Held, edit: RerunEdit, wasAsked: boolean): Notice | null {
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
      // A busy queue or a lost connection says nothing about the sheet: what was wrong with it still is.
      return { ...held, notice: action.notice, problems: action.problems.length > 0 ? action.problems : held.problems };
  }
}

export interface RerunInput {
  draft: RerunDraft;
  defaultDepth: RunDepth | null;
  fields: ProblemFields;
  scope: MissionScope;
  /** The server took the re-run; `signal` is the scope's, for its stream. */
  onStarted: (jobId: string, signal: AbortSignal) => void;
  /** A re-run left while it was starting has settled: the server may have taken it. */
  onLeftStarting: () => void;
  /** The server refused with problems, some of which are now marked on the sheet. */
  onProblems: () => void;
}

export interface Rerun {
  state: RerunState;
  problems: readonly ServerProblem[];
  notice: Notice | null;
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
  const starting = useStartRun(onLeftStarting);
  const [{ rerun, problems, notice }, dispatch] = useReducer(heldReducer, null, (): Held => {
    const state = initRerun(draft, defaultDepth);
    return { rerun: state, problems: placeProblems(draft.problems, fields, state), notice: null };
  });

  const refuse = ({ details }: ReadableFailure, words: string): void => {
    dispatch({ type: "refused", notice: { message: words, details, isRefusal: true },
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
      (failure) => { refuse(failure, failure.message); });
  };

  const start = (): void => {
    const { review: reviewed, depth } = rerun;
    if (starting.isStarting() || reviewed === null) return;
    const signal = scope.signal();
    dispatch({ type: "asked" });
    void starting.start(() => rerunClient.startRerun(draft, reviewed, depth), signal).then((outcome) => {
      if (outcome.kind === "started") onStarted(outcome.jobId, signal);
      // A re-run is never answered with a question; if one came, its words say why nothing started.
      if (outcome.kind === "clarification") {
        refuse({ message: outcome.text, details: [] }, notStartedText(outcome.text));
      }
      if (outcome.kind === "failed") refuse(outcome, notStartedText(outcome.message));
    });
  };

  const spoken = reviewing.pending ? REVIEWING_TEXT : starting.busy ? STARTING_TEXT
    : notice === null ? "" : failureText(notice);
  return { state: rerun, problems, notice, isReviewing: reviewing.pending, isStarting: starting.busy, spoken,
    edit, onTyping, review, start };
}
