/**
 * Streams one job into a ProgressState.
 * - Each job starts from `initProgress(jobId)`; the owner keys its component by job (RunScreen does), so job B never
 *   inherits job A's state.
 * - The effect owns an AbortController joined with the mission scope's `signal` and aborts it on cleanup, so
 *   StrictMode's double effect (or an unmount) never leaves a second connection open.
 * - A `gone` stream (the server forgot the job) ends on the run's own status when a stage has named the run, else
 *   on `lost` with the server's words.
 * - Nothing is dispatched once either signal has aborted.
 */
import { useCallback, useEffect, useReducer, useRef } from "react";

import { getJson, readableMessage } from "../api/client";
import { asRunStatus } from "../api/jobEventGuards";
import type { JobEvent } from "../api/types";
import { outcomeFromRunStatus, type RunOutcome } from "../run/runOutcome";
import { watchJob, type ConnectionState, type JobWatch } from "./jobStream";
import { initProgress, progressReducer, type ProgressAction, type ProgressState } from "./progressState";

export interface JobProgress {
  progress: ProgressState;
  reconnectNow: () => void;
}

type GoneState = Extract<ConnectionState, { kind: "gone" }>;

/** How a forgotten job ended: the run's own status when it has one, else `lost` with the gone or failure message. */
async function outcomeForGone(
  jobId: string,
  runId: string | null,
  gone: GoneState,
  signal: AbortSignal,
): Promise<RunOutcome> {
  const lost = (message: string): RunOutcome => ({ kind: "lost", jobId, runId, message });
  if (runId === null) return lost(gone.message);
  try {
    const run = await getJson(`/api/runs/${encodeURIComponent(runId)}`, asRunStatus, signal);
    return outcomeFromRunStatus(jobId, run) ?? lost(gone.message);
  } catch (error) {
    if (signal.aborted) throw error; // nobody is listening any more: never reported
    return lost(readableMessage(error));
  }
}

/** The run id a stage event names, so a later `gone` can look the run up. */
function runIdOf(event: JobEvent): string | null {
  return event.kind === "stage" ? event.data.run_id : null;
}

export function useJobProgress(jobId: string, signal: AbortSignal): JobProgress {
  const [progress, dispatch] = useReducer(progressReducer, jobId, initProgress);
  const watchRef = useRef<JobWatch | null>(null);

  useEffect(() => {
    const local = new AbortController();
    const scoped = AbortSignal.any([signal, local.signal]);
    const send = (action: ProgressAction): void => {
      if (!scoped.aborted) dispatch(action);
    };
    let runId: string | null = null;

    const endGone = (gone: GoneState): void => {
      outcomeForGone(jobId, runId, gone, scoped).then(
        (outcome) => send({ type: "outcome", outcome }),
        () => undefined, // aborted: the view is gone or watches something else
      );
    };

    const watch = watchJob(
      jobId,
      {
        onEvent: (event) => {
          runId = runIdOf(event) ?? runId;
          send({ type: "event", event, at: performance.now() });
        },
        onClock: (elapsedS) => send({ type: "clock", elapsedS, at: performance.now() }),
        onConnection: (state) => {
          send({ type: "connection", state });
          if (state.kind === "gone") endGone(state);
        },
      },
      { signal: scoped },
    );
    watchRef.current = watch;

    // watchJob reconnects only from `retrying` or `gave_up`; a live or connecting stream is left alone.
    const onVisibility = (): void => {
      if (document.visibilityState === "visible") watch.reconnectNow();
    };
    document.addEventListener("visibilitychange", onVisibility);

    return () => {
      document.removeEventListener("visibilitychange", onVisibility);
      local.abort();
      if (watchRef.current === watch) watchRef.current = null;
    };
  }, [jobId, signal]);

  const reconnectNow = useCallback(() => watchRef.current?.reconnectNow(), []);
  return { progress, reconnectNow };
}
