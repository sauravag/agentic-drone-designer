import { useCallback, useEffect, useState } from "react";

import { getJson, isAbortError, readableMessage } from "../api/client";
import { asRunDetail } from "../api/runDetailGuards";
import type { RunDetail } from "../api/types";

/** The status GET /api/runs/{id} reports while the run's folder is still being written. */
const RUNNING_STATUS = "running";

export type RunDetailState =
  | { kind: "loading" }
  | { kind: "loaded"; detail: RunDetail }
  | { kind: "running" }
  | { kind: "failed"; message: string };

export interface RunDetailLoad {
  state: RunDetailState;
  /** Loads the run again (after a failure, or while it is still being written). */
  retry: () => void;
}

/** The run's results, loaded once per run id and per retry. Each load has its own controller (StrictMode-safe). */
export function useRunDetail(runId: string): RunDetailLoad {
  const [state, setState] = useState<RunDetailState>({ kind: "loading" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const local = new AbortController();
    setState({ kind: "loading" });
    getJson(`/api/runs/${encodeURIComponent(runId)}`, asRunDetail, local.signal).then(
      (detail) => {
        if (local.signal.aborted) return;
        setState(detail.status === RUNNING_STATUS ? { kind: "running" } : { kind: "loaded", detail });
      },
      (error: unknown) => {
        if (local.signal.aborted || isAbortError(error)) return;
        setState({ kind: "failed", message: readableMessage(error) });
      },
    );
    return () => local.abort();
  }, [runId, attempt]);

  const retry = useCallback(() => setAttempt((n) => n + 1), []);
  return { state, retry };
}
