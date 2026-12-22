import { useLayoutEffect, useRef } from "react";

import type { RunOutcome } from "../run/runOutcome";
import { DesigningView } from "./DesigningView";
import type { ProgressState } from "./progressState";
import { useJobProgress } from "./useJobProgress";

/**
 * A run shown by its outcome: what the ended panel and the results start from. `progress` is null for a run opened
 * from history, which was never streamed on this page.
 */
export interface ShownRun {
  outcome: RunOutcome;
  progress: ProgressState | null;
  /** True when focus was on `<body>` or inside the run view, so the ended panel may take it. */
  shouldTakeFocus: boolean;
}

/** How a streamed run ended, with its final progress. */
export interface EndedRun extends ShownRun {
  progress: ProgressState;
}

interface RunScreenProps {
  jobId: string;
  missionName: string;
  signal: AbortSignal;
  onEnded: (ended: EndedRun) => void;
}

/** The rail row of a "Running now" job carries its id; a finished job's row is about to be removed. */
const JOB_ROW_SELECTOR = "[data-job-id]";

/**
 * Focus that the ended panel may move: nowhere in particular, inside the run view about to be replaced, or on this
 * job's own rail row (where Watch put it), which the next jobs refresh removes.
 */
function isFocusOurs(root: HTMLElement | null, jobId: string): boolean {
  const active = document.activeElement;
  if (active === null || active === document.body || (root !== null && root.contains(active))) return true;
  return active.closest(JOB_ROW_SELECTOR)?.getAttribute("data-job-id") === jobId;
}

function RunScreenForJob({ jobId, missionName, signal, onEnded }: RunScreenProps) {
  const { progress, reconnectNow } = useJobProgress(jobId, signal);
  const rootRef = useRef<HTMLDivElement>(null);
  const hasEnded = useRef(false);
  const onEndedRef = useRef(onEnded);
  onEndedRef.current = onEnded;

  // Gate on the outcome alone: once it is set, the connection is never read again. A layout effect, so the owner's
  // swap to the ended panel renders before paint and the Designing view never shows (or speaks) the ended state.
  const { outcome } = progress;
  useLayoutEffect(() => {
    if (outcome === null || hasEnded.current) return;
    hasEnded.current = true;
    onEndedRef.current({ outcome, progress, shouldTakeFocus: isFocusOurs(rootRef.current, jobId) });
  }, [outcome, progress, jobId]);

  return (
    <div ref={rootRef}>
      <DesigningView progress={progress} missionName={missionName} onReconnect={reconnectNow} />
    </div>
  );
}

/** The Designing view for one job. Keyed by job, so watching another job always starts from a fresh state. */
export function RunScreen(props: RunScreenProps) {
  return <RunScreenForJob key={props.jobId} {...props} />;
}
