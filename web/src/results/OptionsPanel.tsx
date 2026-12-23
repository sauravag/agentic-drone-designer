/**
 * The run's options on Overview: what would close the design, and what would make it lighter. The words and the numbers
 * are the server's, shown as text. "Select" opens an option's review; nothing here starts a run.
 */
import { type ReactNode, type RefObject, useId } from "react";

import type { OptionCards, RunOptions } from "../api/types";
import { OpenRerunButton } from "../rerun/OpenRerunButton";
import type { OpenRerun } from "../rerun/useOpenRerun";
import { TextList } from "./DataTableView";
import { ExploreButton, type ExploreControl } from "./ExploreButton";
import { droppedCardsText, EXPLORE_HELP, EXPLORE_LABEL, OPTIONS_REGION, SELECT_LABEL } from "./optionsCopy";
import "./Options.css";

interface CardsProps {
  panel: OptionCards;
  rerun: OpenRerun;
  /** The heading, when focus can be sent to it. */
  headingRef?: RefObject<HTMLHeadingElement>;
}

function Cards({ panel, rerun, headingRef }: CardsProps) {
  const headingId = useId();
  return (
    <div className="options-block">
      <h3 id={headingId} ref={headingRef} tabIndex={headingRef === undefined ? undefined : -1}>{panel.heading}</h3>
      {panel.empty !== null && <p>{panel.empty}</p>}
      {panel.cards.length > 0 && (
        <ul className="option-cards" aria-labelledby={headingId}>
          {panel.cards.map((card, i) => (
            <li key={i} className="option-card">
              <p className="option-title">{card.title}</p>
              <p className="panel-caption">{card.detail}</p>
              <div className="option-actions">
                <OpenRerunButton rerun={rerun} source={card.source} change={card.change} label={SELECT_LABEL}
                  name={`${SELECT_LABEL}: ${card.title}`} />
              </div>
            </li>
          ))}
        </ul>
      )}
      {panel.dropped_cards > 0 && <p className="options-notice">{droppedCardsText(panel.dropped_cards)}</p>}
      {panel.others.length > 0 && (
        <>
          {panel.others_heading !== null && <p className="options-others">{panel.others_heading}</p>}
          <TextList items={panel.others} label={panel.others_heading ?? panel.heading} />
        </>
      )}
    </div>
  );
}

export interface OptionsPanelProps {
  options: RunOptions;
  /** The alternatives shown were not saved, in the server's words. */
  warning: string | null;
  explore: ExploreControl;
  rerun: OpenRerun;
  alternativesRef: RefObject<HTMLHeadingElement>;
}

export function OptionsPanel({ options, warning, explore, rerun, alternativesRef }: OptionsPanelProps): ReactNode {
  const { note, explanation, closure, alternatives, can_explore: canExplore } = options;
  if (note === null && explanation === null && closure === null && alternatives === null && !canExplore) return null;
  return (
    <section className="overview-panel options-panel" aria-label={OPTIONS_REGION}>
      {note !== null && <p>{note}</p>}
      {explanation !== null && <p className="options-explanation">{explanation}</p>}
      {closure !== null && <Cards panel={closure} rerun={rerun} />}
      {canExplore && (
        <div className="option-actions">
          <ExploreButton control={explore} label={EXPLORE_LABEL} help={EXPLORE_HELP} />
        </div>
      )}
      {warning !== null && <p className="options-notice">{warning}</p>}
      {alternatives !== null && <Cards panel={alternatives} rerun={rerun} headingRef={alternativesRef} />}
    </section>
  );
}
