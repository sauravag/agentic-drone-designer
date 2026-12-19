/** Starts a design: `POST /api/runs` with the sheet as it stands. The only code here that calls the API. */
import { useCallback, useEffect, useRef, useState } from "react";

import { ApiRequestError, BAD_RESPONSE_MESSAGE, postJson } from "../api/client";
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
  start: (body: RunRequestBody) => Promise<StartOutcome>;
}

function failed(message: string, details: readonly string[] = []): StartOutcome {
  return { kind: "failed", message, details: [...details] };
}

async function post(body: RunRequestBody): Promise<StartOutcome> {
  try {
    const answer = await postJson(RUNS_PATH, body, asRunStart);
    if (answer.job_id !== null) return { kind: "started", jobId: answer.job_id };
    if (answer.clarification !== null) return { kind: "clarification", text: answer.clarification };
    return failed(BAD_RESPONSE_MESSAGE);
  } catch (error: unknown) {
    // 409 busy / not_started, 422 field errors, 429, 5xx and network faults all arrive as ApiRequestError.
    if (error instanceof ApiRequestError) return failed(error.message, error.fieldErrors);
    // Anything else is a bug or an abort: keep it visible to whoever debugs, and show the person a plain sentence.
    console.error("Starting a run failed unexpectedly:", error);
    return failed(BAD_RESPONSE_MESSAGE);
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

  const start = useCallback(async (body: RunRequestBody): Promise<StartOutcome> => {
    if (inFlight.current) return failed(ALREADY_STARTING_MESSAGE);
    inFlight.current = true;
    setBusy(true);
    try {
      return await post(body);
    } finally {
      inFlight.current = false;
      if (mounted.current) setBusy(false);
    }
  }, []);

  return { busy, start };
}
