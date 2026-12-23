/**
 * The follow-up chips the server built from what the run found, between the chat's messages and its box: a question for
 * the chat, an explore, or an option to review. No chip starts a run.
 */
import type { ReactNode } from "react";

import type { Suggestion } from "../api/types";
import { changeKey, uniqueKeys } from "../rerun/changeKey";
import { OpenRerunButton } from "../rerun/OpenRerunButton";
import type { OpenRerun } from "../rerun/useOpenRerun";
import { ExploreButton, type ExploreControl } from "./ExploreButton";
import { FOLLOW_UPS_LABEL } from "./optionsCopy";
import "./Options.css";

/** What the results screen gives its chat for the chips and the proposals. */
export interface FollowUpActions {
  suggestions: Suggestion[];
  explore: ExploreControl;
  rerun: OpenRerun;
}

interface FollowUpsProps extends FollowUpActions {
  /** The id of the line that says why the chat takes no question now; null when it does. */
  chatOffId: string | null;
  /** The id of the line that says why the chat is closed; null when it is open. */
  closedId: string | null;
  onAsk: (message: string) => void;
}

/** What a chip does, so that focus stays with it, or is let go, when an explore replaces the chips. */
function chipKey(chip: Suggestion): string {
  return chip.kind === "review" ? changeKey(chip.source, chip.change) : `${chip.kind}:${chip.text}`;
}

export function FollowUps({ suggestions, explore, rerun, chatOffId, closedId, onAsk }: FollowUpsProps): ReactNode {
  if (suggestions.length === 0) return null;
  const keys = uniqueKeys(suggestions.map(chipKey));

  function chip(suggestion: Suggestion): ReactNode {
    const { text } = suggestion;
    switch (suggestion.kind) {
      case "chat":
        return (
          <button type="button" className="button" aria-disabled={chatOffId === null ? undefined : true}
            aria-describedby={chatOffId ?? undefined}
            onClick={() => { if (chatOffId === null) onAsk(suggestion.message); }}>
            {text}
          </button>
        );
      case "explore":
        return <ExploreButton control={explore} label={text} />;
      case "review":
        return <OpenRerunButton rerun={rerun} source={suggestion.source} change={suggestion.change} label={text} />;
    }
  }

  return (
    <ul className="follow-ups" aria-label={FOLLOW_UPS_LABEL} aria-describedby={closedId ?? undefined}>
      {suggestions.map((suggestion, i) => <li key={keys[i]}>{chip(suggestion)}</li>)}
    </ul>
  );
}
