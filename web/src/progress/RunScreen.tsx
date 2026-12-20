import { useLayoutEffect, useRef } from "react";

import type { RunOutcome } from "../run/runOutcome";
import { DesigningView } from "./DesigningView";
import type { ProgressState } from "./progressState";
import { useJobProgress } from "./useJobProgress";

/** How a run ended, with its final progress: what the ended panel (and Phase 4's results) start from. */
export interface EndedRun {
  outcome: RunOutcome;
  progress: ProgressState;
  /** True when focus was on `<body>` or inside the run view, so the ended panel may take it. */
  shouldTakeFocus: boolean;
}

interface RunScreenProps {
  jobId: string;
  missionName: string;
  signal: AbortSignal;
  onEnded: (ended: EndedRun) => void;
}

/** Focus that the ended panel may move: nowhere in particular, or inside the run view about to be replaced. */
function isFocusOurs(root: HTMLElement | null): boolean {
  const active = document.activeElement;
  return active === null || active === document.body || (root !== null && root.contains(active));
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
    onEndedRef.current({ outcome, progress, shouldTakeFocus: isFocusOurs(rootRef.current) });
  }, [outcome, progress]);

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
