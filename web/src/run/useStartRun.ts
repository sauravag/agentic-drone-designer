/**
 * Starts a run, a new design or a re-run: the one place that decides what happens to a start when the person leaves
 * while it is on its way. It is never aborted: the browser would say so at once, before the server has listed the job.
 */
import { useCallback, useEffect, useRef, useState } from "react";

import { BAD_RESPONSE_MESSAGE, postJson, readableFailure } from "../api/client";
import { asRunStart } from "../api/guards";
import type { RunRequestBody, RunStartResponse } from "../api/types";

const RUNS_PATH = "/api/runs";
export const ALREADY_STARTING_MESSAGE = "A design is already starting.";

export type StartOutcome =
  | { kind: "started"; jobId: string }
  | { kind: "clarification"; text: string }
  | { kind: "failed"; message: string; details: string[] }
  /** The screen that asked has gone, so the answer is not for it. */
  | { kind: "left" };

export interface StartRun {
  busy: boolean;
  /**
   * `send` posts the start. `signal` is the mission's: once it aborts, the next start may go at once, and this one's
   * outcome is "left" whatever the server answers.
   */
  start: (send: () => Promise<RunStartResponse>, signal: AbortSignal) => Promise<StartOutcome>;
  /** True from a start's first line until it settles or is left, even before React re-renders `busy`. */
  isStarting: () => boolean;
}

function failed(message: string, details: readonly string[] = []): StartOutcome {
  return { kind: "failed", message, details: [...details] };
}

/** `POST /api/runs` with the sheet as it stands. */
export function postRun(body: RunRequestBody): Promise<RunStartResponse> {
  return postJson(RUNS_PATH, body, asRunStart);
}

async function settled(send: () => Promise<RunStartResponse>): Promise<StartOutcome> {
  try {
    const answer = await send();
    if (answer.job_id !== null) return { kind: "started", jobId: answer.job_id };
    if (answer.clarification !== null) return { kind: "clarification", text: answer.clarification };
    return failed(BAD_RESPONSE_MESSAGE);
  } catch (error: unknown) {
    // 409 busy / not_started, 422 field errors, 429, 5xx and network faults keep the server's words; anything else
    // is logged and shown as a plain sentence.
    const { message, details } = readableFailure(error);
    return failed(message, details);
  }
}

/** `onLeft` is called once a start that was left has settled: the server may have taken it, so list the jobs again. */
export function useStartRun(onLeft: () => void): StartRun {
  const [busy, setBusy] = useState(false);
  // The state drives the UI; the ref closes the gap before React re-renders, so a double press posts once.
  const inFlight = useRef<symbol | null>(null);
  const mounted = useRef(true);
  const onLeftNow = useRef(onLeft);
  onLeftNow.current = onLeft;

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const start = useCallback<StartRun["start"]>(async (send, signal) => {
    if (inFlight.current !== null) return failed(ALREADY_STARTING_MESSAGE);
    const own = Symbol("start");
    inFlight.current = own;
    setBusy(true);
    const free = (): void => {
      if (inFlight.current !== own) return; // left, and another has started since
      inFlight.current = null;
      if (mounted.current) setBusy(false);
    };
    signal.addEventListener("abort", free, { once: true });
    const outcome = await settled(send);
    signal.removeEventListener("abort", free);
    free();
    if (!signal.aborted) return outcome;
    onLeftNow.current();
    return { kind: "left" };
  }, []);

  const isStarting = useCallback((): boolean => inFlight.current !== null, []);

  return { busy, start, isStarting };
}
