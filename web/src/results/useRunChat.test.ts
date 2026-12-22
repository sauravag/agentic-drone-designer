import { act, renderHook } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import type { ChatEntry } from "../api/types";
import { fakeFetch } from "../test/fakeFetch";
import { RUN_DETAIL } from "../test/fixtures";
import { useRunChat } from "./useRunChat";

const RUN_ID = RUN_DETAIL.run_id;
const CHAT_PATH = `/api/runs/${encodeURIComponent(RUN_ID)}/chat`;
const QUESTION: ChatEntry = { role: "designer", text: "Could it fly 3 h?", what_ifs: null, stray_text: null,
  rounds_text: null, proposal: null };

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

/** A fetch that answers only when `release` is called, and rejects with AbortError when its signal aborts. */
function heldFetch(): { calls: RequestInit[]; release: (response: Response) => void } {
  const calls: RequestInit[] = [];
  let release: (response: Response) => void = () => undefined;
  vi.stubGlobal("fetch", vi.fn((_path: string, init: RequestInit) => {
    calls.push(init);
    return new Promise<Response>((resolve, reject) => {
      release = resolve;
      init.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
    });
  }));
  return { calls, release: (response) => release(response) };
}

function chatResponse(chat: ChatEntry[], warning: string | null = null): Response {
  return new Response(JSON.stringify({ chat, warning }), { status: 200, headers: { "Content-Type": "application/json" } });
}

test("a send posts the message and takes the server's chat and warning", async () => {
  // Arrange
  const { calls } = fakeFetch({ [`POST ${CHAT_PATH}`]: { status: 200, json: { chat: [QUESTION], warning: "not saved" } } });
  const { result } = renderHook(() => useRunChat(RUN_ID, []));

  // Act
  let sent = false;
  await act(async () => {
    sent = await result.current.send("Could it fly 3 h?");
  });

  // Assert
  expect(sent).toBe(true);
  expect(calls[0]?.body).toEqual({ message: "Could it fly 3 h?" });
  expect(result.current.entries).toEqual([QUESTION]);
  expect(result.current.warning).toBe("not saved");
  expect(result.current.error).toBeNull();
  expect(result.current.sending).toBe(false);
});

test("a failed send keeps the entries and holds the server's words", async () => {
  // Arrange
  fakeFetch({ [`POST ${CHAT_PATH}`]: { status: 502, json: { error: "llm_failed", message: "The LLM is down." } } });
  const { result } = renderHook(() => useRunChat(RUN_ID, [QUESTION]));

  // Act
  let sent = true;
  await act(async () => {
    sent = await result.current.send("again?");
  });

  // Assert
  expect(sent).toBe(false);
  expect(result.current.error).toBe("The LLM is down.");
  expect(result.current.entries).toEqual([QUESTION]);
});

test("a second send while one is in flight sends nothing", async () => {
  // Arrange
  const held = heldFetch();
  const { result } = renderHook(() => useRunChat(RUN_ID, []));

  // Act
  let first: Promise<boolean> = Promise.resolve(false);
  let second = true;
  await act(async () => {
    first = result.current.send("one");
    second = await result.current.send("two");
  });

  // Assert
  expect(second).toBe(false);
  expect(held.calls).toHaveLength(1);
  expect(result.current.sending).toBe(true);
  await act(async () => {
    held.release(chatResponse([QUESTION]));
    await first;
  });
  expect(result.current.sending).toBe(false);
  expect(result.current.entries).toEqual([QUESTION]);
});

test("unmount aborts the request and sets nothing", async () => {
  // Arrange
  const held = heldFetch();
  const errors = vi.spyOn(console, "error");
  const { result, unmount } = renderHook(() => useRunChat(RUN_ID, []));
  let pending: Promise<boolean> = Promise.resolve(true);
  act(() => {
    pending = result.current.send("one");
  });

  // Act
  unmount();
  const sent = await pending;

  // Assert
  expect(held.calls[0]?.signal?.aborted).toBe(true);
  expect(sent).toBe(false);
  expect(errors).not.toHaveBeenCalled();
});

test("a new run id aborts the send and shows that run's chat", async () => {
  // Arrange
  const held = heldFetch();
  const other: ChatEntry = { ...QUESTION, text: "Another run's question" };
  const { result, rerender } = renderHook(({ id, initial }) => useRunChat(id, initial),
    { initialProps: { id: RUN_ID, initial: [QUESTION] } });
  let pending: Promise<boolean> = Promise.resolve(true);
  act(() => {
    pending = result.current.send("one");
  });

  // Act
  rerender({ id: "20261220T000000Z-other", initial: [other] });
  const sent = await act(async () => pending);

  // Assert
  expect(sent).toBe(false);
  expect(held.calls[0]?.signal?.aborted).toBe(true);
  expect(result.current.entries).toEqual([other]);
  expect(result.current.sending).toBe(false);
  expect(result.current.error).toBeNull();
});
