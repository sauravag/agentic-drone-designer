/**
 * The composer's API calls: Preview and Send both go to `POST /api/parse`. Send reuses the preview's answer when the
 * text is unchanged, so a previewed description costs one LLM call, not two. Nothing here parses on a timer.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import type { Dispatch } from "react";

import { ApiRequestError, BAD_RESPONSE_MESSAGE, postJson } from "../api/client";
import { asParseResponse } from "../api/guards";
import type { ParseResponse } from "../api/types";
import type { MissionAction } from "../mission/missionState";

const PARSE_PATH = "/api/parse";

export interface ParsePreview {
  text: string;
  response: ParseResponse;
}

export interface MissionChat {
  busy: boolean;
  preview: ParsePreview | null;
  previewError: string | null;
  runPreview: (text: string) => Promise<void>;
  send: (text: string) => Promise<boolean>;
}

interface ErrorReport {
  message: string;
  details: string[];
}

function parse(text: string, signal: AbortSignal | undefined): Promise<ParseResponse> {
  return postJson(PARSE_PATH, { text }, asParseResponse, signal);
}

/** A readable message for any failure; the client already turns HTTP and network faults into ApiRequestError. */
function reportOf(error: unknown): ErrorReport {
  if (error instanceof ApiRequestError) {
    return { message: error.message, details: [...error.fieldErrors] };
  }
  return { message: BAD_RESPONSE_MESSAGE, details: [] };
}

export function useMissionChat(dispatch: Dispatch<MissionAction>, knownKeys: ReadonlySet<string>): MissionChat {
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState<ParsePreview | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);
  // The state flag drives the UI; the ref closes the gap before React re-renders, so a double click is ignored.
  const inFlight = useRef(false);
  // Aborted on unmount: an in-flight parse is cancelled, and nothing is dispatched or set afterwards.
  const lifetime = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    lifetime.current = controller;
    return () => controller.abort();
  }, []);

  const isGone = (): boolean => lifetime.current?.signal.aborted ?? false;

  const begin = useCallback((): boolean => {
    if (inFlight.current || isGone()) return false;
    inFlight.current = true;
    setBusy(true);
    return true;
  }, []);

  const end = useCallback((): void => {
    inFlight.current = false;
    if (!isGone()) setBusy(false);
  }, []);

  const runPreview = useCallback(
    async (text: string): Promise<void> => {
      if (!begin()) return;
      setPreviewError(null);
      try {
        const response = await parse(text, lifetime.current?.signal);
        if (!isGone()) setPreview({ text, response });
      } catch (error: unknown) {
        if (isGone()) return;
        setPreview(null);
        setPreviewError(reportOf(error).message);
      } finally {
        end();
      }
    },
    [begin, end],
  );

  const send = useCallback(
    async (text: string): Promise<boolean> => {
      if (!begin()) return false;
      dispatch({ type: "userMessage", text });
      try {
        const reused = preview !== null && preview.text === text ? preview.response : null;
        const response = reused ?? (await parse(text, lifetime.current?.signal));
        if (isGone()) return false;
        dispatch({ type: "applyParse", response, knownKeys });
        setPreview(null);
        setPreviewError(null);
        return true;
      } catch (error: unknown) {
        if (isGone()) return false;
        const { message, details } = reportOf(error);
        dispatch({ type: "error", message, details });
        return false;
      } finally {
        end();
      }
    },
    [begin, end, dispatch, knownKeys, preview],
  );

  return { busy, preview, previewError, runPreview, send };
}
