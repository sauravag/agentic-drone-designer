import type { ReactNode } from "react";

import { nameOrUntitled } from "../format/text";
import { ThemeToggle } from "../theme/ThemeToggle";

export interface TopBarProps {
  /**
   * The name to show: the draft's in setup, the run's own while it is designing or ended (a run resumed after a reload
   * may differ from the draft). Shown verbatim (as text) and cut with an ellipsis when it is too long; a blank one
   * shows the rail's "Untitled mission".
   */
  missionName: string;
  /** True while in setup: the design has not started yet, so the "Draft" pill shows. */
  draft: boolean;
  /** The Design aircraft button, or nothing once a design has started. */
  design: ReactNode;
}

export function TopBar({ missionName, draft, design }: TopBarProps): JSX.Element {
  const shown = nameOrUntitled(missionName);
  return (
    <header className="topbar">
      <h1 className="topbar-name" title={shown}>{shown}</h1>
      {draft && <span className="topbar-pill">Draft</span>}
      <div className="topbar-actions">
        <ThemeToggle />
        {design}
      </div>
    </header>
  );
}
