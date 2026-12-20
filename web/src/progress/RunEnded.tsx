import { useId } from "react";

import { endedHeading, type RunOutcome } from "../run/runOutcome";
import { useOutcomeFocusOrAnnouncement } from "./outcomeFocus";
import { ProgressDetails } from "./ProgressDetails";
import type { EndedRun } from "./RunScreen";
import "./Progress.css";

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

/** What the outcome adds below its message. The Shell shows a finished run's results instead of this panel. */
function OutcomeBody({ outcome }: { outcome: RunOutcome }) {
  switch (outcome.kind) {
    case "finished":
    case "failed":
    case "lost":
      return <RunIdLine runId={outcome.runId} />;
    case "question":
      return null;
  }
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
