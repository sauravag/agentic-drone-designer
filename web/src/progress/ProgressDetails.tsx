import { StageCardView } from "./StageCardView";
import { TechnicalLog } from "./TechnicalLog";
import type { ProgressState, StepStatus } from "./progressState";

export const STEP_STATUS_WORDS: Record<StepStatus, string> = { done: "done", current: "in progress", pending: "to do" };

/** The step plan, one card per stage and the folded technical log. */
export function ProgressDetails({ progress }: { progress: ProgressState }) {
  return (
    <>
      <ol aria-label="Steps" className="progress-steps">
        {progress.steps.map((step) => (
          <li key={step.stepId} className={`progress-step progress-step-${step.status}`}
            aria-current={step.status === "current" ? "step" : undefined}>
            {step.text}{" "}
            <span className={step.status === "current" ? "step-status" : "visually-hidden"}>
              {STEP_STATUS_WORDS[step.status]}
            </span>
          </li>
        ))}
      </ol>
      <div className="stage-cards">
        {progress.cards.map((card) => (
          <StageCardView key={card.seq} card={card} />
        ))}
      </div>
      <TechnicalLog lines={progress.log} dropped={progress.logDropped} />
    </>
  );
}
