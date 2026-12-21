/**
 * The Results moment: the run's own design chat docked beside its results, and where the run came from under the
 * heading. The outcome heading is focused or said once (the
 * Phase 3 rule); the results load from GET /api/runs/{id}, and a failed load says why with Try again, Back staying.
 */
import { type ReactNode, useCallback, useEffect, useId, useRef, useState } from "react";

import type { Meta, RunDetail } from "../api/types";
import { useOutcomeFocusOrAnnouncement } from "../progress/outcomeFocus";
import { BACK_TO_SHEET } from "../progress/RunEnded";
import type { ShownRun } from "../progress/RunScreen";
import { endedHeading } from "../run/runOutcome";
import {
  AeroCadPanel, ComponentsPanel, CriticPanel, FlightTestPanel, SizingPanel, ViewerPanel, type PanelProps,
} from "./designPanels";
import { ARCHIVE_LABEL } from "./download";
import { DownloadButton, SpokenStatus } from "./DownloadButton";
import { FilesPanel } from "./FilesPanel";
import { OverviewPanel } from "./OverviewPanel";
import { ReportPanel } from "./ReportPanel";
import { RESULTS_FAILED_PREFIX, RESULTS_LOADING_TEXT, RESULTS_STILL_WRITING_TEXT, TRY_AGAIN } from "./resultsCopy";
import { ResultsTabs, type ResultsTabId } from "./ResultsTabs";
import { RunChat } from "./RunChat";
import { RunDock } from "./RunDock";
import { type Downloads, useDownloads } from "./useDownloads";
import { type RunDetailState, useRunDetail } from "./useRunDetail";
import "./Results.css";

interface ResultsScreenProps {
  run: ShownRun;
  missionName: string;
  llm: Meta["llm"];
  /** The chat box's cap, in characters. */
  chatMaxChars: number;
  onBackToSheet: () => void;
}

function renderPanel(id: ResultsTabId, props: PanelProps): ReactNode {
  switch (id) {
    case "overview": return <OverviewPanel {...props} />;
    case "sizing": return <SizingPanel {...props} />;
    case "components": return <ComponentsPanel {...props} />;
    case "aero": return <AeroCadPanel {...props} />;
    case "viewer": return <ViewerPanel {...props} />;
    case "flight": return <FlightTestPanel {...props} />;
    case "critic": return <CriticPanel {...props} />;
    case "report": return <ReportPanel detail={props.detail} downloads={props.downloads} />;
    case "files": return <FilesPanel detail={props.detail} downloads={props.downloads} />;
  }
}

/** What the load says in words: a failure or a run still being written; nothing while loading or once loaded. */
function loadProblem(state: RunDetailState): string | null {
  if (state.kind === "failed") return `${RESULTS_FAILED_PREFIX} ${state.message}`;
  if (state.kind === "running") return RESULTS_STILL_WRITING_TEXT;
  return null;
}

interface LoadedResultsProps {
  detail: RunDetail;
  missionName: string;
  downloads: Downloads;
}

/** The tabs, starting on Overview. "Open the Files tab" (from a 3D view that cannot draw) selects Files and focuses it. */
function LoadedResults({ detail, missionName, downloads }: LoadedResultsProps) {
  const [active, setActive] = useState<ResultsTabId>("overview");
  const [shouldFocusTab, setShouldFocusTab] = useState(false);
  const tabsRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!shouldFocusTab) return;
    tabsRef.current?.querySelector<HTMLElement>('[role="tab"][aria-selected="true"]')?.focus();
    setShouldFocusTab(false);
  }, [shouldFocusTab, active]);
  const onOpenFiles = useCallback(() => {
    setActive("files");
    setShouldFocusTab(true);
  }, []);
  return (
    <div ref={tabsRef}>
      <ResultsTabs active={active} onSelect={setActive}
        renderPanel={(id) => renderPanel(id, { detail, missionName, onOpenFiles, downloads })} />
    </div>
  );
}

function ArchiveButton({ detail, downloads }: { detail: RunDetail; downloads: Downloads }) {
  const url = detail.archive_url;
  if (url === null) return null;
  return (
    <DownloadButton label={ARCHIVE_LABEL} state={downloads.stateOf(url)}
      onClick={() => { downloads.start(url, `${detail.run_id}.zip`); }} />
  );
}

export function ResultsScreen({ run, missionName, llm, chatMaxChars, onBackToSheet }: ResultsScreenProps) {
  const headingId = useId();
  const heading = endedHeading(run.outcome);
  const { headingRef, spoken } = useOutcomeFocusOrAnnouncement(run.shouldTakeFocus, heading);
  const { state, retry } = useRunDetail(run.outcome.runId ?? "");
  const detail = state.kind === "loaded" ? state.detail : null;
  const problem = loadProblem(state);
  // One set of downloads for the header and every tab: switching tabs never drops one. They abort only when the
  // results screen itself goes (Back or New design), when the user has chosen to leave.
  const downloads = useDownloads();
  const onRetry = (): void => {
    // The button goes while the run loads again: focus waits on the heading rather than falling to the page.
    headingRef.current?.focus();
    retry();
  };

  return (
    // The results come first in the document (the outcome heading is the first thing read); the grid puts the dock on
    // the left on a wide screen.
    <div className="results-layout">
      <section aria-labelledby={headingId} className="results-main">
        <header className="results-header">
          <h2 id={headingId} ref={headingRef} tabIndex={-1}>{heading}</h2>
          <div className="results-actions">
            {state.kind === "loaded" && <ArchiveButton detail={state.detail} downloads={downloads} />}
            <button type="button" onClick={onBackToSheet}>{BACK_TO_SHEET}</button>
          </div>
        </header>
        {detail !== null && detail.lineage !== null && <p className="results-lineage">{detail.lineage.text}</p>}
        <p className="visually-hidden" role="status">{spoken}</p>
        <SpokenStatus downloads={downloads} />
        {/* Always mounted, so a failure is spoken once as it appears; loading itself is never announced. */}
        <div role="status" className="results-load-status">
          {problem !== null && <p>{problem}</p>}
        </div>
        {problem !== null && <button type="button" onClick={onRetry}>{TRY_AGAIN}</button>}
        {state.kind === "loading" && <p aria-busy="true" className="results-loading">{RESULTS_LOADING_TEXT}</p>}
        {state.kind === "loaded" && <LoadedResults detail={state.detail} missionName={missionName} downloads={downloads} />}
      </section>
      <RunDock run={run} chat={detail === null ? null : (
        // Keyed by run id: another run's chat starts over, never showing this one's messages or typed text.
        <RunChat key={detail.run_id} runId={detail.run_id} initial={detail.chat} info={detail.chat_info} llm={llm}
          maxChars={chatMaxChars} />
      )} />
    </div>
  );
}
