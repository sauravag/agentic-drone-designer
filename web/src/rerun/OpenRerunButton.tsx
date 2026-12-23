import { useId } from "react";

import type { ChangeJson, RerunSource } from "../api/types";
import type { OpenRerun } from "./useOpenRerun";

export const OPENING_TEXT = "Opening…";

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
 * `aria-disabled`, so the pressed one keeps its focus; the state shows beside the pressed one only.
 */
export function OpenRerunButton({ rerun, source, change, label, name }: OpenRerunButtonProps) {
  const stateId = useId();
  // The same object, not an equal one: each button holds its own part of the server's answer.
  const isPressed = rerun.pressed !== null && rerun.pressed.change === change;
  const state = !isPressed ? null : rerun.opening ? OPENING_TEXT : rerun.error;
  return (
    <>
      <button type="button" aria-label={name} aria-disabled={rerun.opening ? true : undefined}
        aria-describedby={state === null ? undefined : stateId} onClick={() => { rerun.open(source, change); }}>
        {label}
      </button>
      {/* Off, because the chat's log is a live region: the results' status region is what says it. */}
      {state !== null && (
        <span id={stateId} aria-live="off" className={rerun.opening ? "action-state" : "action-state action-failed"}>
          {state}
        </span>
      )}
    </>
  );
}
