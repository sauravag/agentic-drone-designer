/**
 * The Results moment: the run's own design chat docked beside its results, and where the run came from under the
 * heading. The outcome heading is focused or said once (the Phase 3 rule); its status region also says how a follow-up
 * went (an explore, opening a re-run), whose state lives here so that changing tabs keeps it. The results load from
 * GET /api/runs/{id}, and a failed load says why with Try again, Back staying.
 */
import { type ReactNode, useCallback, useEffect, useId, useRef, useState } from "react";

import type { Meta, RerunDraft, RunDetail, Suggestion } from "../api/types";
import { useOutcomeFocusOrAnnouncement } from "../progress/outcomeFocus";
import { BACK_TO_SHEET } from "../progress/RunEnded";
import type { ShownRun } from "../progress/RunScreen";
import { OpenRerunButton } from "../rerun/OpenRerunButton";
import { useOpenRerun } from "../rerun/useOpenRerun";
import { endedHeading } from "../run/runOutcome";
import {
  AeroCadPanel, ComponentsPanel, CriticPanel, FlightTestPanel, SizingPanel, ViewerPanel, type PanelProps,
} from "./designPanels";
import { ARCHIVE_LABEL } from "./download";
import { DownloadButton, SpokenStatus } from "./DownloadButton";
import { FilesPanel } from "./FilesPanel";
import { EDIT_LABEL } from "./optionsCopy";
import { OptionsPanel } from "./OptionsPanel";
import { OverviewPanel } from "./OverviewPanel";
import { ReportPanel } from "./ReportPanel";
import { RESULTS_FAILED_PREFIX, RESULTS_LOADING_TEXT, RESULTS_STILL_WRITING_TEXT, TRY_AGAIN } from "./resultsCopy";
import { ResultsTabs, type ResultsTabId } from "./ResultsTabs";
import { RunChat } from "./RunChat";
import { RunDock } from "./RunDock";
import { type Downloads, useDownloads } from "./useDownloads";
import { useExplore } from "./useExplore";
import { useExploreFocus } from "./useExploreFocus";
import { useLatestText } from "./useLatestText";
import { type RunDetailState, useRunDetail } from "./useRunDetail";
import "./Results.css";

interface ResultsScreenProps {
  run: ShownRun;
  missionName: string;
  llm: Meta["llm"];
  /** The chat box's cap, in characters. */
  chatMaxChars: number;
  onBackToSheet: () => void;
  /** Shows a re-run's draft: the run's sheet to edit, or a proposal with its review. Nothing has run yet. */
  onOpenRerun: (draft: RerunDraft) => void;
}

/** No follow-ups until the run has loaded; one array, so nothing re-renders for it. */
const NO_SUGGESTIONS: Suggestion[] = [];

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
  optionsPanel: ReactNode;
  active: ResultsTabId;
  onSelect: (id: ResultsTabId) => void;
}

/** The tabs. "Open the Files tab" (from a 3D view that cannot draw) selects Files and focuses it. */
function LoadedResults({ detail, missionName, downloads, optionsPanel, active, onSelect }: LoadedResultsProps) {
  const [shouldFocusTab, setShouldFocusTab] = useState(false);
  const tabsRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!shouldFocusTab) return;
    tabsRef.current?.querySelector<HTMLElement>('[role="tab"][aria-selected="true"]')?.focus();
    setShouldFocusTab(false);
  }, [shouldFocusTab, active]);
  const onOpenFiles = useCallback(() => {
    onSelect("files");
    setShouldFocusTab(true);
  }, [onSelect]);
  return (
    <div ref={tabsRef}>
      <ResultsTabs active={active} onSelect={onSelect}
        renderPanel={(id) => renderPanel(id, { detail, missionName, onOpenFiles, downloads, optionsPanel })} />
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

export function ResultsScreen(props: ResultsScreenProps) {
  const { run, missionName, llm, chatMaxChars, onBackToSheet, onOpenRerun } = props;
  const runId = run.outcome.runId ?? "";
  const headingId = useId();
  const heading = endedHeading(run.outcome);
  const { headingRef, spoken: outcomeSpoken } = useOutcomeFocusOrAnnouncement(run.shouldTakeFocus, heading);
  const { state, retry } = useRunDetail(runId);
  const detail = state.kind === "loaded" ? state.detail : null;
  const problem = loadProblem(state);
  // One set of downloads for the header and every tab: switching tabs never drops one. They abort only when the
  // results screen itself goes (Back or New design), when the user has chosen to leave.
  const downloads = useDownloads();
  const [active, setActive] = useState<ResultsTabId>("overview");
  const showOverview = useCallback(() => { setActive("overview"); }, []);
  const explore = useExplore(runId, detail?.options ?? null, detail?.suggestions ?? NO_SUGGESTIONS);
  const { controlFor, alternativesRef } = useExploreFocus(explore, showOverview, headingRef);
  const rerun = useOpenRerun(runId, onOpenRerun);
  const spoken = useLatestText([outcomeSpoken, explore.spoken, rerun.error ?? ""]);
  const optionsPanel = explore.options !== null && (
    <OptionsPanel options={explore.options} warning={explore.warning} explore={controlFor("panel")} rerun={rerun}
      alternativesRef={alternativesRef} />
  );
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
            {detail !== null && <OpenRerunButton rerun={rerun} source="manual" change={null} label={EDIT_LABEL} />}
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
        {state.kind === "loaded" && (
          <LoadedResults detail={state.detail} missionName={missionName} downloads={downloads}
            optionsPanel={optionsPanel} active={active} onSelect={setActive} />
        )}
      </section>
      <RunDock run={run} chat={detail === null ? null : (
        // Keyed by run id: another run's chat starts over, never showing this one's messages or typed text.
        <RunChat key={detail.run_id} runId={detail.run_id} initial={detail.chat} info={detail.chat_info} llm={llm}
          maxChars={chatMaxChars}
          followUps={{ suggestions: explore.suggestions, explore: controlFor("chip"), rerun }} />
      )} />
    </div>
  );
}
