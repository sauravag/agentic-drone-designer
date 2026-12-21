import type { StageCard } from "../api/types";
import { StageCardView } from "../progress/StageCardView";
import "./Overview.css";

export function stagesSummaryText(count: number): string {
  return `How the design was reached (${count} stages)`;
}

/** Every stage card the run recorded, folded away. Cards are looked up by position: a stage can repeat. */
export function StagesList({ stages }: { stages: StageCard[] }) {
  if (stages.length === 0) return null;
  return (
    <details className="stages-list">
      <summary>{stagesSummaryText(stages.length)}</summary>
      <div className="stage-cards">
        {stages.map((card, index) => <StageCardView key={index} card={{ ...card, seq: index }} />)}
      </div>
    </details>
  );
}
