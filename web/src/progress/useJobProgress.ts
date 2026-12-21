/**
 * Streams one job into a ProgressState.
 * - Each job starts from `initProgress(jobId)`; the owner keys its component by job (RunScreen does), so job B never
 *   inherits job A's state.
 * - The effect owns an AbortController joined with the mission scope's `signal` and aborts it on cleanup, so
 *   StrictMode's double effect (or an unmount) never leaves a second connection open.
 * - A `gone` stream (the server forgot the job) ends on the run's own status when a stage has named the run, else
 *   on `lost` with the server's words.
 * - Nothing is dispatched once either signal has aborted: `send` is the one gate.
 */
import { useCallback, useEffect, useReducer, useRef } from "react";

import { getJson, readableMessage } from "../api/client";
import { asRunStatus } from "../api/jobEventGuards";
import { outcomeFromRunStatus, type RunOutcome } from "../run/runOutcome";
import { watchJob, type ConnectionState, type JobWatch } from "./jobStream";
import { initProgress, progressReducer, type ProgressAction, type ProgressState } from "./progressState";

export interface JobProgress {
  progress: ProgressState;
  reconnectNow: () => void;
}

type GoneState = Extract<ConnectionState, { kind: "gone" }>;

/** An action, or a thunk that builds it only if it will be dispatched (so an aborted read is never described). */
type LazyAction = ProgressAction | (() => ProgressAction);

function lostOutcome(jobId: string, runId: string | null, message: string): RunOutcome {
  return { kind: "lost", jobId, runId, message };
}

/**
 * How a forgotten job ended: the run's own status when a stage has named the run, else `lost` with the gone message.
 * A failed status read rejects; the caller turns it into `lost` with that failure's words.
 */
async function outcomeForGone(
  jobId: string,
  runId: string | null,
  gone: GoneState,
  signal: AbortSignal,
): Promise<RunOutcome> {
  if (runId === null) return lostOutcome(jobId, runId, gone.message);
  const run = await getJson(`/api/runs/${encodeURIComponent(runId)}`, asRunStatus, signal);
  return outcomeFromRunStatus(jobId, run) ?? lostOutcome(jobId, runId, gone.message);
}

export function useJobProgress(jobId: string, signal: AbortSignal): JobProgress {
  const [progress, dispatch] = useReducer(progressReducer, jobId, initProgress);
  const watchRef = useRef<JobWatch | null>(null);
  // The latest rendered state, read when the stream ends `gone`: the reducer is the one source of the run id.
  const progressRef = useRef(progress);
  progressRef.current = progress;

  useEffect(() => {
    const local = new AbortController();
    const scoped = AbortSignal.any([signal, local.signal]);
    const send = (action: LazyAction): void => {
      if (scoped.aborted) return;
      dispatch(typeof action === "function" ? action() : action);
    };

    const endGone = (gone: GoneState): void => {
      const { runId } = progressRef.current;
      outcomeForGone(jobId, runId, gone, scoped).then(
        (outcome) => send({ type: "outcome", outcome }),
        (error: unknown) => send(() => ({ type: "outcome", outcome: lostOutcome(jobId, runId, readableMessage(error)) })),
      );
    };

    const watch = watchJob(
      jobId,
      {
        onEvent: (event) => send({ type: "event", event, at: performance.now() }),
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
