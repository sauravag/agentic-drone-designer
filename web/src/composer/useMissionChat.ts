/**
 * The composer's API calls: Preview and Send both go to `POST /api/parse`. Send reuses the preview's answer when the
 * text is unchanged, so a previewed description costs one LLM call, not two. Nothing here parses on a timer.
 */
import { useCallback, useRef, useState } from "react";
import type { Dispatch } from "react";

import { postJson, readableFailure } from "../api/client";
import { asParseResponse } from "../api/guards";
import type { ParseResponse } from "../api/types";
import type { MissionScope } from "../mission/missionScope";
import type { MissionAction } from "../mission/missionState";

const PARSE_PATH = "/api/parse";

export interface ParsePreview {
  text: string;
  response: ParseResponse;
}

/** Why the preview of `text` failed: shown only while the box still holds that text, as a preview is. */
export interface PreviewFailure {
  text: string;
  message: string;
}

/** A failure and the mission it belongs to: once that mission moves on (a run starts or opens, New design), it is dropped. */
interface ScopedFailure extends PreviewFailure {
  signal: AbortSignal;
}

/** Which call a parse in flight serves: Send fills the sheet, Preview only shows chips. */
export type ParseKind = "send" | "preview";

export interface MissionChat {
  busy: boolean;
  /** The parse in flight, or null; `busy` is `pending !== null`. */
  pending: ParseKind | null;
  preview: ParsePreview | null;
  /** The last failed preview, while the mission it was made in is still current; null otherwise. */
  previewError: PreviewFailure | null;
  runPreview: (text: string) => Promise<void>;
  send: (text: string) => Promise<boolean>;
}

function parse(text: string, signal: AbortSignal): Promise<ParseResponse> {
  return postJson(PARSE_PATH, { text }, asParseResponse, signal);
}

/**
 * `scope` owns the mission's async work: a parse takes the current mission's signal, and its answer is applied only
 * while that signal is live, so New design (or unmounting) cancels it and a late answer is dropped.
 */
export function useMissionChat(
  dispatch: Dispatch<MissionAction>,
  knownKeys: ReadonlySet<string>,
  scope: MissionScope,
): MissionChat {
  const [pending, setPending] = useState<ParseKind | null>(null);
  const [preview, setPreview] = useState<ParsePreview | null>(null);
  const [failure, setFailure] = useState<ScopedFailure | null>(null);
  // The signal of the parse in flight. The state flag drives the UI; the ref closes the gap before React re-renders,
  // so a double click is ignored. A cancelled parse no longer counts, so the fresh mission can parse at once.
  const inFlight = useRef<AbortSignal | null>(null);

  const begin = useCallback((kind: ParseKind): AbortSignal | null => {
    const signal = scope.signal();
    if (signal.aborted) return null; // unmounted
    if (inFlight.current !== null && !inFlight.current.aborted) return null;
    inFlight.current = signal;
    setPending(kind);
    return signal;
  }, [scope]);

  /** Only the parse in flight clears busy: a cancelled one that settles late leaves a newer parse alone. */
  const end = useCallback((signal: AbortSignal): void => {
    if (inFlight.current !== signal) return;
    inFlight.current = null;
    setPending(null);
  }, []);

  const runPreview = useCallback(
    async (text: string): Promise<void> => {
      const signal = begin("preview");
      if (signal === null) return;
      setFailure(null);
      try {
        const response = await parse(text, signal);
        if (!signal.aborted) setPreview({ text, response });
      } catch (error: unknown) {
        if (signal.aborted) return;
        setPreview(null);
        setFailure({ text, message: readableFailure(error).message, signal });
      } finally {
        end(signal);
      }
    },
    [begin, end],
  );

  const send = useCallback(
    async (text: string): Promise<boolean> => {
      const signal = begin("send");
      if (signal === null) return false;
      dispatch({ type: "userMessage", text });
      try {
        const reused = preview !== null && preview.text === text ? preview.response : null;
        const response = reused ?? (await parse(text, signal));
        if (signal.aborted) return false;
        dispatch({ type: "applyParse", response, knownKeys });
        setPreview(null);
        setFailure(null);
        return true;
      } catch (error: unknown) {
        if (signal.aborted) return false;
        const { message, details } = readableFailure(error);
        dispatch({ type: "error", message, details });
        return false;
      } finally {
        end(signal);
      }
    },
    [begin, end, dispatch, knownKeys, preview],
  );

  // A run that starts or opens renews the scope, so a failure from before it is not said again after Back.
  const previewError = failure === null || failure.signal.aborted ? null : { text: failure.text, message: failure.message };
  return { busy: pending !== null, pending, preview, previewError, runPreview, send };
}
