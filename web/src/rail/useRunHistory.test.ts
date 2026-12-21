import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { NETWORK_ERROR_MESSAGE } from "../api/client";
import type { RunListItem, RunPage } from "../api/types";
import { fakeFetch } from "../test/fakeFetch";
import { RUN_PAGE, RUN_PAGE_2 } from "../test/fixtures";
import { useRunHistory } from "./useRunHistory";

/**
 * Page 1 of a history that holds one more run than the first page shows (RUN_PAGE_2 is that run). The page size is 3
 * so that the three rows shown fill page 1 and the next request is for page 2.
 */
const PAGE_1: RunPage = { ...RUN_PAGE, page_size: 3, total: 4, has_more: true };
const ROUTES = {
  "GET /api/runs?page=1": { status: 200, json: PAGE_1 },
  "GET /api/runs?page=2": { status: 200, json: RUN_PAGE_2 },
};

/** A page-2 answer that never finishes, so a test can act while the request is in flight. */
const STALLED = { response: () => new Response(new ReadableStream(), { status: 200, headers: { "Content-Type": "application/json" } }) };

function runNamed(index: number): RunListItem {
  return { ...RUN_PAGE.items[0]!, run_id: `run-${index}`, mission_name: `Run ${index}` };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

test("show more appends the next page without duplicates", async () => {
  fakeFetch({
    ...ROUTES,
    // A server that shifted: page 2 repeats a run already listed.
    "GET /api/runs?page=2": { status: 200, json: { ...RUN_PAGE_2, items: [PAGE_1.items[2]!, ...RUN_PAGE_2.items] } },
  });
  const { result } = renderHook(() => useRunHistory());
  await waitFor(() => expect(result.current.items).toHaveLength(3));
  expect(result.current.hasMore).toBe(true);
  expect(result.current.total).toBe(4);

  act(() => result.current.loadMore());
  expect(result.current.isLoadingMore).toBe(true);
  await waitFor(() => expect(result.current.items).toHaveLength(4));

  expect(result.current.items.map((run) => run.run_id)).toEqual([
    ...PAGE_1.items.map((run) => run.run_id), RUN_PAGE_2.items[0]!.run_id,
  ]);
  expect(result.current.hasMore).toBe(false);
  expect(result.current.isLoadingMore).toBe(false);
  expect(result.current.loadMoreError).toBeNull();
});

test("refresh keeps the later rows", async () => {
  const { calls } = fakeFetch(ROUTES);
  const { result } = renderHook(() => useRunHistory());
  await waitFor(() => expect(result.current.items).toHaveLength(3));
  act(() => result.current.loadMore());
  await waitFor(() => expect(result.current.items).toHaveLength(4));

  act(() => result.current.refresh());
  await waitFor(() => expect(calls.filter((call) => call.path === "/api/runs?page=1")).toHaveLength(2));
  await act(async () => { await Promise.resolve(); });

  expect(result.current.items.map((run) => run.run_id)).toEqual([
    ...PAGE_1.items.map((run) => run.run_id), RUN_PAGE_2.items[0]!.run_id,
  ]);
  expect(result.current.hasMore).toBe(false);
});

test("a refresh puts a new run first and leaves the rest in order", async () => {
  const fresh = runNamed(99);
  let first = true;
  fakeFetch({
    ...ROUTES,
    "GET /api/runs?page=1": () => {
      if (first) {
        first = false;
        return { status: 200, json: PAGE_1 };
      }
      return { status: 200, json: { ...PAGE_1, total: 5, items: [fresh, ...PAGE_1.items.slice(0, 2)] } };
    },
  });
  const { result } = renderHook(() => useRunHistory());
  await waitFor(() => expect(result.current.items).toHaveLength(3));
  act(() => result.current.refresh());
  await waitFor(() => expect(result.current.items).toHaveLength(4));

  expect(result.current.items.map((run) => run.run_id)).toEqual([
    "run-99", PAGE_1.items[0]!.run_id, PAGE_1.items[1]!.run_id, PAGE_1.items[2]!.run_id,
  ]);
});

test("a failed show more keeps the list and says so", async () => {
  fakeFetch({ "GET /api/runs?page=1": ROUTES["GET /api/runs?page=1"] });
  const { result } = renderHook(() => useRunHistory());
  await waitFor(() => expect(result.current.items).toHaveLength(3));

  act(() => result.current.loadMore());
  await waitFor(() => expect(result.current.loadMoreError).toBe(NETWORK_ERROR_MESSAGE));

  expect(result.current.items).toHaveLength(3);
  expect(result.current.error).toBeNull();
  expect(result.current.isLoadingMore).toBe(false);
  expect(result.current.hasMore).toBe(true);
});

test("show more asks for the page after the rows already shown", async () => {
  const fifty = Array.from({ length: 50 }, (_, index) => runNamed(index));
  const { calls } = fakeFetch({
    "GET /api/runs?page=1": { status: 200, json: { ...RUN_PAGE, items: fifty, total: 80, has_more: true } },
    "GET /api/runs?page=2": { status: 200, json: { ...RUN_PAGE_2, items: [runNamed(50)], total: 80 } },
  });
  const { result } = renderHook(() => useRunHistory());
  await waitFor(() => expect(result.current.items).toHaveLength(50));

  act(() => result.current.loadMore());
  await waitFor(() => expect(result.current.items).toHaveLength(51));

  expect(calls.map((call) => call.path)).toEqual(["/api/runs?page=1", "/api/runs?page=2"]);
});

test("show more does nothing while one is in flight", async () => {
  const { calls } = fakeFetch(ROUTES);
  const { result } = renderHook(() => useRunHistory());
  await waitFor(() => expect(result.current.items).toHaveLength(3));

  act(() => {
    result.current.loadMore();
    result.current.loadMore();
  });
  await waitFor(() => expect(result.current.items).toHaveLength(4));

  expect(calls.filter((call) => call.path === "/api/runs?page=2")).toHaveLength(1);
});

test("a refresh aborts a show more in flight and ignores its late answer", async () => {
  const { calls } = fakeFetch({ ...ROUTES, "GET /api/runs?page=2": STALLED });
  const { result } = renderHook(() => useRunHistory());
  await waitFor(() => expect(result.current.items).toHaveLength(3));

  act(() => result.current.loadMore());
  await waitFor(() => expect(calls.some((call) => call.path === "/api/runs?page=2")).toBe(true));
  act(() => result.current.refresh());

  expect(calls.find((call) => call.path === "/api/runs?page=2")!.init.signal?.aborted).toBe(true);
  expect(result.current.isLoadingMore).toBe(false);
  await waitFor(() => expect(calls.filter((call) => call.path === "/api/runs?page=1")).toHaveLength(2));
  await act(async () => { await Promise.resolve(); });
  expect(result.current.items).toHaveLength(3);
});

test("unmounting aborts a show more in flight", async () => {
  const { calls } = fakeFetch({ ...ROUTES, "GET /api/runs?page=2": STALLED });
  const { result, unmount } = renderHook(() => useRunHistory());
  await waitFor(() => expect(result.current.items).toHaveLength(3));
  act(() => result.current.loadMore());
  await waitFor(() => expect(calls.some((call) => call.path === "/api/runs?page=2")).toBe(true));

  unmount();

  expect(calls.find((call) => call.path === "/api/runs?page=2")!.init.signal?.aborted).toBe(true);
});

test("a show more that adds nothing new is treated as caught up, until the next refresh", async () => {
  // The server's pages shifted: page 2 holds only rows already listed, though total says one more exists.
  const { calls } = fakeFetch({
    ...ROUTES,
    "GET /api/runs?page=2": { status: 200, json: { ...RUN_PAGE_2, items: [PAGE_1.items[0]!] } },
  });
  const { result } = renderHook(() => useRunHistory());
  await waitFor(() => expect(result.current.items).toHaveLength(3));

  act(() => result.current.loadMore());
  await waitFor(() => expect(result.current.isLoadingMore).toBe(false));
  await waitFor(() => expect(calls.some((call) => call.path === "/api/runs?page=2")).toBe(true));

  expect(result.current.items).toHaveLength(3);
  expect(result.current.hasMore).toBe(false);
  act(() => result.current.loadMore());
  expect(calls.filter((call) => call.path === "/api/runs?page=2")).toHaveLength(1);

  act(() => result.current.refresh());
  await waitFor(() => expect(result.current.hasMore).toBe(true));
});

test("a refresh clears the show more error", async () => {
  fakeFetch({ "GET /api/runs?page=1": ROUTES["GET /api/runs?page=1"] });
  const { result } = renderHook(() => useRunHistory());
  await waitFor(() => expect(result.current.items).toHaveLength(3));
  act(() => result.current.loadMore());
  await waitFor(() => expect(result.current.loadMoreError).not.toBeNull());

  act(() => result.current.refresh());
  await waitFor(() => expect(result.current.loadMoreError).toBeNull());
});
