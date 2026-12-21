/**
 * One run's design chat: the saved entries, and a send that posts one question at a time. The server answers with
 * the whole chat, which replaces what is shown. Another run id aborts the send in flight and starts over from that
 * run's entries; Task 11 also keys `RunChat` by run id, so this is a second guard, not the only one.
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
  /** The last answer's warning (it was not saved, say); null when it had none, or while a new send is in flight. */
  warning: string | null;
  /** True when the server answered; false when it failed, another send is in flight, or the chat moved on. */
  send: (text: string) => Promise<boolean>;
}

interface ChatView {
  runId: string;
  entries: ChatEntry[];
  sending: boolean;
  error: string | null;
  warning: string | null;
}

function freshView(runId: string, initial: ChatEntry[]): ChatView {
  return { runId, entries: initial, sending: false, error: null, warning: null };
}

function chatPath(runId: string): string {
  return `/api/runs/${encodeURIComponent(runId)}/chat`;
}

export function useRunChat(runId: string, initial: ChatEntry[]): RunChatState {
  const [view, setView] = useState<ChatView>(() => freshView(runId, initial));
  // Another run: start over from its entries during render, so the old run's chat is never shown for it.
  const shown = view.runId === runId ? view : freshView(runId, initial);
  if (shown !== view) setView(shown);
  // The send in flight. The state flag drives the UI; the ref closes the gap before React re-renders, so a double
  // press posts once. Unmounting or another run id aborts it, and nothing is set after an abort.
  const inFlight = useRef<AbortController | null>(null);

  useEffect(() => () => {
    inFlight.current?.abort();
    inFlight.current = null;
  }, [runId]);

  const send = useCallback(async (text: string): Promise<boolean> => {
    if (inFlight.current !== null) return false;
    const controller = new AbortController();
    inFlight.current = controller;
    // The last outcome goes as the question leaves: the status empties, so whatever this send ends with (even the
    // same warning again) is a change that is announced, and an old warning never comes back after a failure.
    setView((current) => ({ ...current, sending: true, error: null, warning: null }));
    try {
      const response = await postJson(chatPath(runId), { message: text }, asChatResponse, controller.signal);
      if (controller.signal.aborted) return false;
      setView((current) => ({ ...current, entries: response.chat, warning: response.warning }));
      return true;
    } catch (failure: unknown) {
      if (controller.signal.aborted) return false;
      setView((current) => ({ ...current, error: readableMessage(failure) }));
      return false;
    } finally {
      if (inFlight.current === controller) inFlight.current = null;
      if (!controller.signal.aborted) setView((current) => ({ ...current, sending: false }));
    }
  }, [runId]);

  return { entries: shown.entries, sending: shown.sending, error: shown.error, warning: shown.warning, send };
}
