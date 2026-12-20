import { useEffect, useId, useRef, useState } from "react";

import { endedHeading, type RunOutcome } from "../run/runOutcome";
import { ProgressDetails } from "./ProgressDetails";
import type { EndedRun } from "./RunScreen";
import "./Progress.css";

export const RESULTS_PENDING_TEXT = "Results open here in the next update.";
export const BACK_TO_SHEET = "Back to the mission sheet";

interface RunEndedProps {
  ended: EndedRun;
  onBackToSheet: () => void;
}

function RunIdLine({ runId }: { runId: string | null }) {
  if (runId === null) return null;
  return (
    <p>
      Run <code className="mono">{runId}</code>
    </p>
  );
}

/** What the outcome adds below its message. Phase 4 replaces the `finished` branch with the results view. */
function OutcomeBody({ outcome }: { outcome: RunOutcome }) {
  switch (outcome.kind) {
    case "finished":
      return (
        <>
          <p>{RESULTS_PENDING_TEXT}</p>
          <RunIdLine runId={outcome.runId} />
        </>
      );
    case "failed":
    case "lost":
      return <RunIdLine runId={outcome.runId} />;
    case "question":
      return null;
  }
}

/**
 * The outcome is said once, either way. Focus is decided once, on mount, and never pulled out of the rail or the
 * sheet later.
 * - The panel takes focus: the heading itself is read, so the status region stays empty.
 * - It does not: the panel's own status region speaks it. The Designing view (and its region) unmounts on the same
 *   commit, so the region exists empty first and the change is what a screen reader speaks.
 */
function useOutcomeFocusOrAnnouncement(shouldTakeFocus: boolean, heading: string) {
  const headingRef = useRef<HTMLHeadingElement>(null);
  const shouldTakeFocusRef = useRef(shouldTakeFocus);
  const isFocusDecided = useRef(false);
  const [spoken, setSpoken] = useState("");
  useEffect(() => {
    if (!isFocusDecided.current && shouldTakeFocusRef.current) headingRef.current?.focus();
    isFocusDecided.current = true;
    const isHeadingFocused = headingRef.current !== null && document.activeElement === headingRef.current;
    setSpoken(isHeadingFocused ? "" : `${heading}.`);
  }, [heading]);
  return { headingRef, spoken };
}

export function RunEnded({ ended, onBackToSheet }: RunEndedProps) {
  const { outcome, progress, shouldTakeFocus } = ended;
  const headingId = useId();
  const heading = endedHeading(outcome);
  const { headingRef, spoken } = useOutcomeFocusOrAnnouncement(shouldTakeFocus, heading);

  return (
    <section aria-labelledby={headingId} className="run-ended">
      <h2 id={headingId} ref={headingRef} tabIndex={-1}>
        {heading}
      </h2>
      {outcome.message !== null && <p>{outcome.message}</p>}
      <OutcomeBody outcome={outcome} />
      <button type="button" onClick={onBackToSheet}>
        {BACK_TO_SHEET}
      </button>
      <ProgressDetails progress={progress} />
      <p className="visually-hidden" role="status">
        {spoken}
      </p>
    </section>
  );
}
