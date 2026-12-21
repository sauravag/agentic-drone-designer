/**
 * One run's design chat: the saved entries, and a send that posts one question at a time. The server answers with
 * the whole chat, which replaces what is shown. The caller remounts this (keys it by run id) for another run.
 */
import { useCallback, useEffect, useRef, useState } from "react";

import { postJson, readableMessage } from "../api/client";
import { asChatResponse } from "../api/chatGuards";
import type { ChatEntry } from "../api/types";

export interface RunChatState {
  entries: ChatEntry[];
  sending: boolean;
  /** The server's words for the last failed send; null after a success or while a new send is in flight. */
  error: string | null;
  /** The last answer's warning (it was not saved, say); null when it had none. */
  warning: string | null;
  /** True when the server answered; false when it failed, another send is in flight, or the chat unmounted. */
  send: (text: string) => Promise<boolean>;
}

function chatPath(runId: string): string {
  return `/api/runs/${encodeURIComponent(runId)}/chat`;
}

export function useRunChat(runId: string, initial: ChatEntry[]): RunChatState {
  const [entries, setEntries] = useState<ChatEntry[]>(initial);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [warning, setWarning] = useState<string | null>(null);
  // The send in flight. The state flag drives the UI; the ref closes the gap before React re-renders, so a double
  // press posts once. Unmounting aborts it, and nothing is set after an abort.
  const inFlight = useRef<AbortController | null>(null);

  useEffect(() => () => inFlight.current?.abort(), []);

  const send = useCallback(async (text: string): Promise<boolean> => {
    if (inFlight.current !== null) return false;
    const controller = new AbortController();
    inFlight.current = controller;
    setSending(true);
    setError(null);
    try {
      const response = await postJson(chatPath(runId), { message: text }, asChatResponse, controller.signal);
      if (controller.signal.aborted) return false;
      setEntries(response.chat);
      setWarning(response.warning);
      return true;
    } catch (failure: unknown) {
      if (controller.signal.aborted) return false;
      setError(readableMessage(failure));
      return false;
    } finally {
      inFlight.current = null;
      if (!controller.signal.aborted) setSending(false);
    }
  }, [runId]);

  return { entries, sending, error, warning, send };
}
