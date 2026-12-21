import { type KeyboardEvent, type ReactNode, useEffect, useId, useRef, useState } from "react";
import "./Results.css";

export type ResultsTabId =
  "overview" | "sizing" | "components" | "aero" | "viewer" | "flight" | "critic" | "report" | "files";

export const RESULTS_TABS: ReadonlyArray<{ id: ResultsTabId; label: string }> = [
  { id: "overview", label: "Overview" },
  { id: "sizing", label: "Sizing" },
  { id: "components", label: "Components" },
  { id: "aero", label: "Aero & CAD" },
  { id: "viewer", label: "3D" },
  { id: "flight", label: "Flight test" },
  { id: "critic", label: "Critic" },
  { id: "report", label: "Report" },
  { id: "files", label: "Files" },
];

interface ResultsTabsProps {
  active: ResultsTabId;
  onSelect: (id: ResultsTabId) => void;
  renderPanel: (id: ResultsTabId) => ReactNode;
}

/** Where an arrow, Home or End key sends focus; null for any other key. Arrows wrap. */
function targetIndex(key: string, from: number, count: number): number | null {
  if (key === "ArrowRight") return (from + 1) % count;
  if (key === "ArrowLeft") return (from - 1 + count) % count;
  if (key === "Home") return 0;
  if (key === "End") return count - 1;
  return null;
}

/**
 * The WAI-ARIA tabs pattern with manual activation: arrows, Home and End move focus only; Enter or Space (the
 * buttons' own click) selects. Only the selected panel is rendered, so leaving a tab unmounts what it held.
 */
export function ResultsTabs({ active, onSelect, renderPanel }: ResultsTabsProps) {
  const base = useId();
  const [focusedId, setFocusedId] = useState<ResultsTabId>(active);
  // The tab stop follows the selection when it changes from outside (e.g. a reset) ...
  useEffect(() => { setFocusedId(active); }, [active]);
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const tabId = (id: ResultsTabId) => `${base}-tab-${id}`;
  const panelId = (id: ResultsTabId) => `${base}-panel-${id}`;

  function onKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    const next = targetIndex(event.key, index, RESULTS_TABS.length);
    const target = next === null ? undefined : RESULTS_TABS[next];
    if (next === null || target === undefined) return;
    event.preventDefault();
    setFocusedId(target.id);
    tabRefs.current[next]?.focus();
  }

  return (
    <div className="results-tabs">
      <div
        role="tablist"
        aria-label="Results"
        className="results-tablist"
        onBlur={(event) => {
          // ... and returns to the selected tab when focus leaves the tablist.
          if (!event.currentTarget.contains(event.relatedTarget)) setFocusedId(active);
        }}
      >
        {RESULTS_TABS.map((tab, index) => (
          <button
            key={tab.id}
            ref={(el) => { tabRefs.current[index] = el; }}
            type="button"
            role="tab"
            id={tabId(tab.id)}
            aria-selected={tab.id === active}
            aria-controls={tab.id === active ? panelId(tab.id) : undefined}
            tabIndex={tab.id === focusedId ? 0 : -1}
            className="results-tab"
            onKeyDown={(event) => onKeyDown(event, index)}
            onFocus={() => setFocusedId(tab.id)}
            onClick={() => onSelect(tab.id)}
          >
            {tab.label}
          </button>
        ))}
      </div>
      <div role="tabpanel" id={panelId(active)} aria-labelledby={tabId(active)} tabIndex={0} className="results-tabpanel">
        {renderPanel(active)}
      </div>
    </div>
  );
}
