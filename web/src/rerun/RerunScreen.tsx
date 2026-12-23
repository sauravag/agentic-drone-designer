/**
 * The re-run in the main column. First the edit step, beside the run's own mission sheet; then the review, which lists
 * every old -> new value before anything runs. Its one status region says what a request is doing, or why it was
 * refused.
 */
import { useEffect, useId, useRef } from "react";

import type { RerunDraft, RerunReview } from "../api/types";
import { DataTableView } from "../results/DataTableView";
import { DesignButton } from "../run/DesignButton";
import { KnobBoxes } from "./KnobBoxes";
import "./Rerun.css";
import {
  CANCEL_LABEL, CHANGES_CAPTION, depthLine, EDIT_POINTER, EDIT_VALUES_LABEL, editHeading, PROBLEMS_HEADING,
  RERUN_BUSY_LABEL, RERUN_LABEL, REVIEW_HEADING,
} from "./rerunCopy";
import type { ServerProblem } from "./serverProblems";
import type { Notice, Rerun } from "./useRerun";

/** One re-run per page, so a fixed id is unique; "Edit the values" focuses it when no field changed. */
export const RERUN_HEADING_ID = "rerun-heading";

interface RerunScreenProps {
  rerun: Rerun;
  draft: RerunDraft;
  missionName: string;
  /** The recorded depth, or the chosen one, in words. */
  depthText: string;
  knobErrors: ReadonlyMap<string, string>;
  /** "Review changes", as on the sheet. */
  reviewButton: JSX.Element;
  onEditValues: () => void;
  onCancel: () => void;
}

/** The refusal's own sentence, then every problem; the status region speaks both. */
function Problems({ notice, problems }: { notice: Notice | null; problems: readonly ServerProblem[] }) {
  const headingId = useId();
  return (
    <>
      {notice !== null && <p className={notice.isRefusal ? "rerun-refusal" : "rerun-notice"}>{notice.message}</p>}
      {problems.length > 0 && (
        <div className="rerun-problems">
          <h3 id={headingId}>{PROBLEMS_HEADING}</h3>
          <ul aria-labelledby={headingId}>{problems.map(({ text }, i) => <li key={i}>{text}</li>)}</ul>
        </div>
      )}
    </>
  );
}

function CancelButton({ onCancel }: { onCancel: () => void }) {
  return <button type="button" className="button" onClick={onCancel}>{CANCEL_LABEL}</button>;
}

function EditStep({ rerun, draft, knobErrors, reviewButton, onCancel }: RerunScreenProps) {
  return (
    <>
      {/* The review's caption says these there. */}
      {draft.assumptions_note !== null && <p>{draft.assumptions_note}</p>}
      {draft.kit_note !== null && <p>{draft.kit_note}</p>}
      <p>{EDIT_POINTER}</p>
      <KnobBoxes fields={draft.knobs} values={rerun.state.knobs} errors={knobErrors}
        onChange={(key, value) => { rerun.edit({ type: "setKnob", key, value }); }} />
      <div className="rerun-actions">
        {reviewButton}
        <CancelButton onCancel={onCancel} />
      </div>
    </>
  );
}

function ReviewStep({ review, rerun, draft, depthText, onEditValues, onCancel }:
  RerunScreenProps & { review: RerunReview }) {
  const { isStarting } = rerun;
  return (
    <>
      <p className="rerun-caption">{review.caption}</p>
      <DataTableView table={review.rows} caption={CHANGES_CAPTION} rowHeaders />
      <p>{depthLine(depthText)}</p>
      <div className="rerun-actions">
        <DesignButton label={RERUN_LABEL} busyLabel={RERUN_BUSY_LABEL} blocker={draft.depth.problem} busy={isStarting}
          onStart={rerun.start} />
        <button type="button" className="button" aria-disabled={isStarting ? true : undefined}
          onClick={() => { if (!isStarting) onEditValues(); }}>
          {EDIT_VALUES_LABEL}
        </button>
        <CancelButton onCancel={onCancel} />
      </div>
    </>
  );
}

export function RerunScreen(props: RerunScreenProps) {
  const { rerun, missionName } = props;
  const { review } = rerun.state;
  const isReview = review !== null;
  const headingRef = useRef<HTMLHeadingElement>(null);
  const hasOpened = useRef(false);
  // On opening, and when a review arrives. Going back to the edit step is the sheet's to focus.
  useEffect(() => {
    if (isReview || !hasOpened.current) headingRef.current?.focus();
    hasOpened.current = true;
  }, [isReview]);

  return (
    <section aria-labelledby={RERUN_HEADING_ID} className="rerun">
      <h2 id={RERUN_HEADING_ID} ref={headingRef} tabIndex={-1}>
        {isReview ? REVIEW_HEADING : editHeading(missionName)}
      </h2>
      <p className="visually-hidden" role="status">{rerun.spoken}</p>
      <Problems notice={rerun.notice} problems={rerun.problems} />
      {review === null ? <EditStep {...props} /> : <ReviewStep {...props} review={review} />}
    </section>
  );
}
