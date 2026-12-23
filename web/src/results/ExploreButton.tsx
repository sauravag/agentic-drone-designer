import { useId } from "react";

import { EXPLORE_BUSY_TEXT } from "./optionsCopy";

export interface ExploreControl {
  exploring: boolean;
  /** Why the explore this control started failed. */
  error: string | null;
  onPress: (button: HTMLElement) => void;
}

interface ExploreButtonProps {
  control: ExploreControl;
  label: string;
  /** What it does, in a line under it. */
  help?: string;
}

/** Starts an explore. While one runs it is `aria-disabled` with the reason, never `disabled`, so focus stays on it. */
export function ExploreButton({ control: { exploring, error, onPress }, label, help }: ExploreButtonProps) {
  const helpId = useId();
  const stateId = useId();
  const state = exploring ? EXPLORE_BUSY_TEXT : error;
  const shownHelp = exploring ? undefined : help;
  const describedBy = [shownHelp === undefined ? null : helpId, state === null ? null : stateId]
    .filter((id) => id !== null).join(" ");
  return (
    <>
      <button type="button" className="button" aria-disabled={exploring ? true : undefined}
        aria-describedby={describedBy || undefined} onClick={(event) => { onPress(event.currentTarget); }}>
        {label}
      </button>
      {shownHelp !== undefined && <span id={helpId} className="action-state">{shownHelp}</span>}
      {state !== null && (
        <span id={stateId} aria-busy={exploring ? true : undefined}
          className={exploring ? "action-state" : "action-state action-failed"}>{state}</span>
      )}
    </>
  );
}
