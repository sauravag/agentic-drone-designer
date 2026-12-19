import { useId } from "react";

import "./Run.css";

export interface DesignButtonProps {
  /** Why a run can't start, shown beside the button; null when it can. */
  blocker: string | null;
  busy: boolean;
  onStart: () => void;
  /** Called when a blocked button is pressed: the place to take the person to the first problem. */
  onBlocked?: () => void;
}

/**
 * "Design aircraft". While blocked it is `aria-disabled`, not `disabled`: it stays in the Tab order with its reason as
 * its description, and pressing it calls `onBlocked`, never `onStart`. While starting it is truly disabled.
 */
export function DesignButton({ blocker, busy, onStart, onBlocked }: DesignButtonProps) {
  const reasonId = useId();
  const blocked = blocker !== null;
  const onClick = (): void => {
    if (busy) return;
    if (blocked) onBlocked?.();
    else onStart();
  };
  return (
    <div className="design-action">
      <button type="button" className="design-button" disabled={busy} aria-disabled={blocked ? true : undefined}
        aria-describedby={blocked ? reasonId : undefined} onClick={onClick}>
        {busy ? "Starting…" : "Design aircraft"}
      </button>
      {blocked && <p id={reasonId} className="design-blocker">{blocker}</p>}
    </div>
  );
}
