import type { ReactNode } from "react";

import { ProgressDetails } from "../progress/ProgressDetails";
import type { EndedRun } from "../progress/RunScreen";
import { designedInText, STEPS_AND_CARDS } from "./resultsCopy";

interface RunDockProps {
  ended: EndedRun;
  thread: ReactNode;
}

/** The conversation that led to the run, how long it took, and its steps and stage cards folded away. */
export function RunDock({ ended, thread }: RunDockProps) {
  const { outcome, progress } = ended;
  const elapsedS = "elapsedS" in outcome ? outcome.elapsedS : null;
  return (
    <aside aria-label="Design thread" className="results-dock">
      {thread}
      {elapsedS !== null && <p className="results-designed-in">{designedInText(elapsedS)}</p>}
      <details className="results-steps">
        <summary>{STEPS_AND_CARDS}</summary>
        <ProgressDetails progress={progress} />
      </details>
    </aside>
  );
}
