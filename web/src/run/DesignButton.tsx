import { useId } from "react";

import "./Run.css";

export interface DesignButtonProps {
  /** Why a run can't start, shown beside the button; null when it can. */
  blocker: string | null;
  busy: boolean;
  onStart: () => void;
  /** What the button says, and says while busy; the mission sheet's own by default. */
  label?: string;
  busyLabel?: string;
  /** Called when a blocked button is pressed: the place to take the person to the first problem. */
  onBlocked?: () => void;
}

/**
 * "Design aircraft", or another button that starts something. While blocked it is `aria-disabled`, not `disabled`: it stays in the Tab order with its reason as
 * its description, and pressing it calls `onBlocked`, never `onStart`. While starting it is `aria-disabled` too, so the
 * focus stays on it, and a press does nothing.
 */
export function DesignButton(props: DesignButtonProps) {
  const { blocker, busy, onStart, onBlocked, label = "Design aircraft", busyLabel = "Starting…" } = props;
  const reasonId = useId();
  const blocked = blocker !== null;
  const onClick = (): void => {
    if (busy) return;
    if (blocked) onBlocked?.();
    else onStart();
  };
  return (
    <div className="design-action">
      <button type="button" className="design-button" aria-disabled={blocked || busy ? true : undefined}
        aria-describedby={blocked ? reasonId : undefined} onClick={onClick}>
        {busy ? busyLabel : label}
      </button>
      {blocked && <p id={reasonId} className="design-blocker">{blocker}</p>}
    </div>
  );
}
