import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { NETWORK_ERROR_MESSAGE } from "../api/client";
import { fakeFetch } from "../test/fakeFetch";
import { RAW_RUN_DETAIL, rawRunDetail } from "../test/fixtures";
import { useRunDetail } from "./useRunDetail";

const RUN_ID = "20261219T101500Z-g1-demo";
const PATH = `/api/runs/${RUN_ID}`;
const ROUTE = `GET ${PATH}`;

afterEach(() => {
  vi.unstubAllGlobals();
});

test("loads the run and reports loaded", async () => {
  const { calls } = fakeFetch({ [ROUTE]: { status: 200, json: RAW_RUN_DETAIL } });

  const { result } = renderHook(() => useRunDetail(RUN_ID));

  expect(result.current.state).toEqual({ kind: "loading" });
  await waitFor(() => expect(result.current.state.kind).toBe("loaded"));
  const { state } = result.current;
  expect(state.kind === "loaded" && state.detail.run_id).toBe(RUN_ID);
  expect(calls.map((c) => c.path)).toEqual([PATH]);
});

test("the run id is percent-encoded into the path", async () => {
  const { calls } = fakeFetch({});
  renderHook(() => useRunDetail("a b/c"));
  await waitFor(() => expect(calls).toHaveLength(1));
  expect(calls[0]?.path).toBe("/api/runs/a%20b%2Fc");
});

test("a failed load reports the server's words and retry fetches again", async () => {
  const notFound = { error: "not_found", message: "No run with that id." };
  const { calls } = fakeFetch({ [ROUTE]: { status: 404, json: notFound } });
  const { result } = renderHook(() => useRunDetail(RUN_ID));
  await waitFor(() => expect(result.current.state).toEqual({ kind: "failed", message: "No run with that id." }));

  const second = fakeFetch({ [ROUTE]: { status: 200, json: RAW_RUN_DETAIL } });
  act(() => {
    result.current.retry();
  });

  expect(result.current.state).toEqual({ kind: "loading" });
  await waitFor(() => expect(result.current.state.kind).toBe("loaded"));
  expect(calls).toHaveLength(1);
  expect(second.calls.map((c) => c.path)).toEqual([PATH]);
});

test("a network failure reads as the network sentence", async () => {
  fakeFetch({});
  const { result } = renderHook(() => useRunDetail(RUN_ID));
  await waitFor(() => expect(result.current.state).toEqual({ kind: "failed", message: NETWORK_ERROR_MESSAGE }));
});

test("a run still being written reads running", async () => {
  const raw = rawRunDetail();
  raw.status = "running";
  fakeFetch({ [ROUTE]: { status: 200, json: raw } });
  const { result } = renderHook(() => useRunDetail(RUN_ID));
  await waitFor(() => expect(result.current.state).toEqual({ kind: "running" }));
});

test("unmount aborts the request and sets nothing after", async () => {
  let release = (): void => undefined;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  const { calls } = fakeFetch({ [ROUTE]: { status: 200, json: RAW_RUN_DETAIL } });
  const routed = globalThis.fetch;
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const answer = routed(input, init);
    await gate;
    return answer;
  });
  const consoleError = vi.spyOn(console, "error");
  const { result, unmount } = renderHook(() => useRunDetail(RUN_ID));

  unmount();
  await act(async () => { release(); });

  expect(calls[0]?.init.signal?.aborted).toBe(true);
  expect(result.current.state).toEqual({ kind: "loading" });
  expect(consoleError).not.toHaveBeenCalled();
  consoleError.mockRestore();
});
