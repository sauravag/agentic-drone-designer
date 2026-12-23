import { useId } from "react";

import { endedHeading } from "../run/runOutcome";
import { useOutcomeFocusOrAnnouncement } from "./outcomeFocus";
import { ProgressDetails } from "./ProgressDetails";
import type { ShownRun } from "./RunScreen";
import "./Progress.css";

export const BACK_TO_SHEET = "Back to the mission sheet";

interface RunEndedProps {
  ended: ShownRun;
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
      <RunIdLine runId={outcome.runId} />
      <button type="button" className="button" onClick={onBackToSheet}>
        {BACK_TO_SHEET}
      </button>
      {progress !== null && <ProgressDetails progress={progress} />}
      <p className="visually-hidden" role="status">
        {spoken}
      </p>
    </section>
  );
}
