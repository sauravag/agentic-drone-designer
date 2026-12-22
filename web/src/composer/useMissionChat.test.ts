import { act, renderHook } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { BAD_RESPONSE_MESSAGE, NETWORK_ERROR_MESSAGE } from "../api/client";
import type { MissionAction } from "../mission/missionState";
import { useMissionScope, type MissionScope } from "../mission/missionScope";
import { fakeFetch } from "../test/fakeFetch";
import { parseResponse } from "../test/fixtures";
import { useMissionChat } from "./useMissionChat";

const KNOWN_KEYS: ReadonlySet<string> = new Set(["endurance_hours", "payload_mass_kg"]);
const PARSE_ROUTE = "POST /api/parse";

afterEach(() => {
  vi.unstubAllGlobals();
});

function renderChat() {
  const dispatch = vi.fn<(action: MissionAction) => void>();
  let scope: MissionScope | undefined;
  const { result, unmount, rerender } = renderHook(() => {
    scope = useMissionScope();
    return useMissionChat(dispatch, KNOWN_KEYS, scope);
  });
  return { dispatch, result, unmount, rerender, renew: () => scope!.renew() };
}

function actionTypes(dispatch: ReturnType<typeof vi.fn>): string[] {
  return dispatch.mock.calls.map(([action]) => (action as MissionAction).type);
}

test("send posts the text and applies the parse", async () => {
  const response = parseResponse({ fields: { endurance_hours: 6 } });
  const { calls } = fakeFetch({ [PARSE_ROUTE]: { status: 200, json: response } });
  const { dispatch, result } = renderChat();

  let sent = false;
  await act(async () => {
    sent = await result.current.send("2 hours");
  });

  expect(sent).toBe(true);
  expect(calls[0]!.body).toEqual({ text: "2 hours" });
  expect(actionTypes(dispatch)).toEqual(["userMessage", "applyParse"]);
  expect(dispatch).toHaveBeenNthCalledWith(1, { type: "userMessage", text: "2 hours" });
  expect(dispatch).toHaveBeenNthCalledWith(2, { type: "applyParse", response, knownKeys: KNOWN_KEYS });
  expect(result.current.busy).toBe(false);
});

test("a clarification is applied so it shows as the agent's reply", async () => {
  const response = parseResponse({ status: "clarification", clarification: "Fixed-wing or multirotor?" });
  fakeFetch({ [PARSE_ROUTE]: { status: 200, json: response } });
  const { dispatch, result } = renderChat();

  await act(async () => {
    await result.current.send("a drone");
  });

  expect(dispatch).toHaveBeenLastCalledWith({ type: "applyParse", response, knownKeys: KNOWN_KEYS });
});

test("send after a preview of the same text reuses it", async () => {
  const response = parseResponse({ fields: { endurance_hours: 6 } });
  const { calls } = fakeFetch({ [PARSE_ROUTE]: { status: 200, json: response } });
  const { dispatch, result } = renderChat();

  await act(async () => {
    await result.current.runPreview("x");
  });
  expect(result.current.preview).toEqual({ text: "x", response });
  expect(dispatch).not.toHaveBeenCalled();

  await act(async () => {
    await result.current.send("x");
  });

  expect(calls).toHaveLength(1);
  expect(actionTypes(dispatch)).toEqual(["userMessage", "applyParse"]);
  expect(result.current.preview).toBeNull();
});

test("send after a preview of different text parses again", async () => {
  const { calls } = fakeFetch({ [PARSE_ROUTE]: { status: 200, json: parseResponse({}) } });
  const { result } = renderChat();

  await act(async () => {
    await result.current.runPreview("x");
  });
  await act(async () => {
    await result.current.send("y");
  });

  expect(calls.map((c) => c.body)).toEqual([{ text: "x" }, { text: "y" }]);
});

test("a rate-limited send posts the server message and keeps the text", async () => {
  const message = "Too many descriptions in a minute. Wait a moment and try again.";
  fakeFetch({ [PARSE_ROUTE]: { status: 429, json: { error: "rate_limited", message, field_errors: [] } } });
  const { dispatch, result } = renderChat();

  let sent: boolean | undefined;
  await act(async () => {
    sent = await result.current.send("x");
  });

  expect(sent).toBe(false);
  expect(dispatch).toHaveBeenLastCalledWith({ type: "error", message, details: [] });
  expect(result.current.busy).toBe(false);
});

test("an LLM failure and a network failure each post a readable error", async () => {
  fakeFetch({ [PARSE_ROUTE]: { status: 502, json: { error: "llm_failed", message: "The LLM call failed." } } });
  const { dispatch, result } = renderChat();
  await act(async () => {
    await result.current.send("x");
  });
  expect(dispatch).toHaveBeenLastCalledWith({ type: "error", message: "The LLM call failed.", details: [] });

  fakeFetch({});
  await act(async () => {
    await result.current.send("x");
  });
  expect(dispatch).toHaveBeenLastCalledWith({ type: "error", message: NETWORK_ERROR_MESSAGE, details: [] });
});

test("a failed preview sets previewError and posts nothing", async () => {
  fakeFetch({});
  const { dispatch, result } = renderChat();

  await act(async () => {
    await result.current.runPreview("x");
  });

  expect(result.current.previewError).toEqual({ text: "x", message: NETWORK_ERROR_MESSAGE });
  expect(result.current.preview).toBeNull();
  expect(dispatch).not.toHaveBeenCalled();
});

test("a failed preview is dropped once its mission moves on (a run starts, a run opens, New design)", async () => {
  fakeFetch({});
  const { result, rerender, renew } = renderChat();
  await act(async () => {
    await result.current.runPreview("x");
  });

  renew();
  rerender();

  expect(result.current.previewError).toBeNull();
});

/** Holds every fetch until `release()`, so a call stays in flight. */
function gatedParse(): { calls: ReturnType<typeof fakeFetch>["calls"]; release: () => void } {
  let release = (): void => undefined;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  const { calls } = fakeFetch({ [PARSE_ROUTE]: { status: 200, json: parseResponse({ fields: { endurance_hours: 6 } }) } });
  const routedFetch = globalThis.fetch;
  vi.stubGlobal("fetch", async (...args: Parameters<typeof fetch>) => {
    await gate;
    return routedFetch(...args);
  });
  return { calls, release: () => release() };
}

test("unmounting aborts an in-flight send and dispatches nothing more", async () => {
  const { calls, release } = gatedParse();
  const { dispatch, result, unmount } = renderChat();

  let pending: Promise<boolean> | undefined;
  await act(async () => {
    pending = result.current.send("x");
  });
  unmount();
  release();
  const sent = await pending;

  expect(calls[0]!.init.signal?.aborted).toBe(true);
  expect(sent).toBe(false);
  expect(actionTypes(dispatch)).toEqual(["userMessage"]);
});

test("unmounting aborts an in-flight preview", async () => {
  const { calls, release } = gatedParse();
  const { result, unmount } = renderChat();

  let pending: Promise<void> | undefined;
  await act(async () => {
    pending = result.current.runPreview("x");
  });
  unmount();
  release();
  await pending;

  expect(calls[0]!.init.signal?.aborted).toBe(true);
});

test("a second call while one is in flight is ignored", async () => {
  const { calls, release } = gatedParse();
  const { result } = renderChat();

  let first: Promise<boolean> | undefined;
  let second: boolean | undefined;
  await act(async () => {
    first = result.current.send("x");
  });
  expect(result.current.busy).toBe(true);
  await act(async () => {
    second = await result.current.send("x");
    await result.current.runPreview("x");
  });
  await act(async () => {
    release();
    await first;
  });

  expect(second).toBe(false);
  expect(calls).toHaveLength(1);
  expect(result.current.busy).toBe(false);
});

test("an unexpected error is logged, then posted with the generic message", async () => {
  // An error that is not an ApiRequestError: the client re-throws aborts as they are.
  const unexpected = new DOMException("The operation was aborted.", "AbortError");
  vi.stubGlobal("fetch", () => Promise.reject(unexpected));
  const logged = vi.spyOn(console, "error").mockImplementation(() => undefined);
  const { dispatch, result } = renderChat();

  await act(async () => {
    await result.current.send("x");
  });

  expect(dispatch).toHaveBeenLastCalledWith({ type: "error", message: BAD_RESPONSE_MESSAGE, details: [] });
  expect(logged).toHaveBeenCalledWith("Unexpected failure talking to the API:", unexpected);
  logged.mockRestore();
});

test("a new mission cancels an in-flight send and drops its late result", async () => {
  const { calls, release } = gatedParse();
  const { dispatch, result, renew } = renderChat();

  let pending: Promise<boolean> | undefined;
  await act(async () => {
    pending = result.current.send("x");
  });
  act(() => {
    renew();
  });
  let sent: boolean | undefined;
  await act(async () => {
    release();
    sent = await pending;
  });

  expect(calls[0]!.init.signal?.aborted).toBe(true);
  expect(sent).toBe(false);
  expect(actionTypes(dispatch)).toEqual(["userMessage"]);
  expect(result.current.busy).toBe(false);
});

test("a new mission drops a late preview, and the next parse can start at once", async () => {
  const { calls, release } = gatedParse();
  const { result, renew } = renderChat();

  let pending: Promise<void> | undefined;
  await act(async () => {
    pending = result.current.runPreview("x");
  });
  act(() => {
    renew();
  });
  let second: Promise<void> | undefined;
  await act(async () => {
    second = result.current.runPreview("y");
  });
  await act(async () => {
    release();
    await pending;
    await second;
  });

  expect(calls.map((c) => c.body)).toEqual([{ text: "x" }, { text: "y" }]);
  expect(result.current.preview?.text).toBe("y");
  expect(result.current.busy).toBe(false);
});

test("pending says which parse is in flight: a send or a preview", async () => {
  const { release } = gatedParse();
  const { result } = renderChat();
  expect(result.current.pending).toBeNull();

  let preview: Promise<void> | undefined;
  await act(async () => {
    preview = result.current.runPreview("x");
  });
  expect(result.current.pending).toBe("preview");
  await act(async () => {
    release();
    await preview;
  });
  expect(result.current.pending).toBeNull();

  const second = gatedParse();
  let send: Promise<boolean> | undefined;
  await act(async () => {
    send = result.current.send("y");
  });
  expect(result.current.pending).toBe("send");
  await act(async () => {
    second.release();
    await send;
  });
});
