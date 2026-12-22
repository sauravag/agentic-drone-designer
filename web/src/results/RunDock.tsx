import type { ReactNode } from "react";

import { ProgressDetails } from "../progress/ProgressDetails";
import type { ShownRun } from "../progress/RunScreen";
import { designedInText, STEPS_AND_CARDS } from "./resultsCopy";

interface RunDockProps {
  run: ShownRun;
  /** The run's own design chat; null until the run has loaded. */
  chat: ReactNode;
}

/**
 * "This run" (not the chat's own "Design chat", so the two landmarks are told apart): the run's design chat, how long the run took, and its steps and stage cards folded away. A run opened from history
 * was never streamed here, so it has no steps to fold.
 */
export function RunDock({ run, chat }: RunDockProps) {
  const { outcome, progress } = run;
  const elapsedS = "elapsedS" in outcome ? outcome.elapsedS : null;
  return (
    <aside aria-label="This run" className="results-dock">
      {chat}
      {elapsedS !== null && <p className="results-designed-in">{designedInText(elapsedS)}</p>}
      {progress !== null && (
        <details className="results-steps">
          <summary>{STEPS_AND_CARDS}</summary>
          <ProgressDetails progress={progress} />
        </details>
      )}
    </aside>
  );
}
