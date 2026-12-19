import type { ReactNode } from "react";

import { ThemeToggle } from "../theme/ThemeToggle";

export interface TopBarProps {
  /** The sheet's mission name, shown verbatim (as text) and cut with an ellipsis when it is too long. */
  missionName: string;
  /** True while in setup: the design has not started yet. */
  draft: boolean;
  /** The Design aircraft button, or nothing once a design has started. */
  design: ReactNode;
}

export function TopBar({ missionName, draft, design }: TopBarProps): JSX.Element {
  return (
    <header className="topbar">
      <h1 className="topbar-name" title={missionName}>{missionName}</h1>
      {draft && <span className="topbar-pill">Draft</span>}
      <div className="topbar-actions">
        <ThemeToggle />
        {design}
      </div>
    </header>
  );
}
