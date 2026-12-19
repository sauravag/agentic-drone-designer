/** Starts a design: `POST /api/runs` with the sheet as it stands. The only code here that calls the API. */
import { useCallback, useEffect, useRef, useState } from "react";

import { BAD_RESPONSE_MESSAGE, postJson, readableFailure } from "../api/client";
import { asRunStart } from "../api/guards";
import type { RunRequestBody } from "../api/types";

const RUNS_PATH = "/api/runs";
export const ALREADY_STARTING_MESSAGE = "A design is already starting.";

export type StartOutcome =
  | { kind: "started"; jobId: string }
  | { kind: "clarification"; text: string }
  | { kind: "failed"; message: string; details: string[] };

export interface StartRun {
  busy: boolean;
  /** `signal` is the mission's: aborting it cancels the post (the caller then drops whatever comes back). */
  start: (body: RunRequestBody, signal?: AbortSignal) => Promise<StartOutcome>;
  /** True from a start's first line until it settles, even before React re-renders `busy`. */
  isStarting: () => boolean;
}

function failed(message: string, details: readonly string[] = []): StartOutcome {
  return { kind: "failed", message, details: [...details] };
}

async function post(body: RunRequestBody, signal: AbortSignal | undefined): Promise<StartOutcome> {
  try {
    const answer = await postJson(RUNS_PATH, body, asRunStart, signal);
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

export function useStartRun(): StartRun {
  const [busy, setBusy] = useState(false);
  // The state drives the UI; the ref closes the gap before React re-renders, so a double press posts once.
  const inFlight = useRef(false);
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const start = useCallback(async (body: RunRequestBody, signal?: AbortSignal): Promise<StartOutcome> => {
    if (inFlight.current) return failed(ALREADY_STARTING_MESSAGE);
    inFlight.current = true;
    setBusy(true);
    try {
      return await post(body, signal);
    } finally {
      inFlight.current = false;
      if (mounted.current) setBusy(false);
    }
  }, []);

  const isStarting = useCallback((): boolean => inFlight.current, []);

  return { busy, start, isStarting };
}
