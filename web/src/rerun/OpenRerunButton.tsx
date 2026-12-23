import { useId } from "react";

import type { ChangeJson, RerunSource } from "../api/types";
import { changeKey } from "./changeKey";
import type { OpenRerun } from "./useOpenRerun";

export const OPENING_TEXT = "Opening…";
export const OTHER_OPENING_TEXT = "Wait: another change is being opened.";

interface OpenRerunButtonProps {
  rerun: OpenRerun;
  source: RerunSource;
  /** The proposal to review; null for an edit by hand. */
  change: ChangeJson | null;
  label: string;
  /** The accessible name when the label alone would repeat on the page; it starts with the label. */
  name?: string;
}

/**
 * A button that opens a change for review and never runs it. While a draft is being opened every such button is
 * `aria-disabled` with the reason, so the pressed one keeps its focus. How it goes shows beside the pressed one.
 */
export function OpenRerunButton({ rerun, source, change, label, name }: OpenRerunButtonProps) {
  const stateId = useId();
  // An option's card and its chip open the same change, so both say how it went.
  const isPressed = rerun.pressed === changeKey(source, change);
  const state = !isPressed ? null : rerun.opening ? OPENING_TEXT : rerun.error;
  const isWaiting = rerun.opening && !isPressed;
  return (
    <>
      <button type="button" className="button" aria-label={name} aria-disabled={rerun.opening ? true : undefined}
        aria-describedby={state === null && !isWaiting ? undefined : stateId}
        onClick={() => { rerun.open(source, change); }}>
        {label}
      </button>
      {isWaiting && <span id={stateId} hidden>{OTHER_OPENING_TEXT}</span>}
      {/* Off, because the chat's log is a live region: the results' status region is what says it. */}
      {state !== null && (
        <span id={stateId} aria-live="off" className={rerun.opening ? "action-state" : "action-state action-failed"}>
          {state}
        </span>
      )}
    </>
  );
}
