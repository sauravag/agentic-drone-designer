import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { NETWORK_ERROR_MESSAGE, SERVER_FAULT_MESSAGE } from "../api/client";
import { fakeFetch, type FakeRoutes } from "../test/fakeFetch";
import { META_HOST, REFERENCES, SCHEMA } from "../test/fixtures";
import { useBootstrap } from "./useBootstrap";

const META_ROUTE = "GET /api/meta";
const ALL_ROUTES: FakeRoutes = {
  [META_ROUTE]: { status: 200, json: META_HOST },
  "GET /api/schema": { status: 200, json: SCHEMA },
  "GET /api/references": { status: 200, json: REFERENCES },
};

afterEach(() => {
  vi.unstubAllGlobals();
});

test("loads meta, schema and references together", async () => {
  // Arrange
  const { calls } = fakeFetch(ALL_ROUTES);

  // Act
  const { result } = renderHook(() => useBootstrap());

  // Assert
  expect(result.current.state).toBe("loading");
  await waitFor(() => expect(result.current.state).toBe("ready"));
  const ready = result.current;
  if (ready.state !== "ready") throw new Error("not ready");
  expect(ready.schema.layout).toEqual(SCHEMA.layout);
  expect(ready.meta).toEqual(META_HOST);
  expect(ready.references).toEqual(REFERENCES);
  expect(calls.map((call) => call.path).sort()).toEqual(["/api/meta", "/api/references", "/api/schema"]);
  // One controller for the three requests: they share a signal.
  const signals = new Set(calls.map((call) => call.init.signal));
  expect(signals.size).toBe(1);
});

test("a failure shows a retryable message", async () => {
  // Arrange: meta is unrouted, which reads as a network failure.
  const routes: FakeRoutes = { ...ALL_ROUTES };
  delete routes[META_ROUTE];
  fakeFetch(routes);
  const { result } = renderHook(() => useBootstrap());
  await waitFor(() => expect(result.current.state).toBe("error"));
  const failed = result.current;
  if (failed.state !== "error") throw new Error("not an error");
  expect(failed.message).toBe(NETWORK_ERROR_MESSAGE);

  // Act: the server comes up, and the person retries.
  fakeFetch(ALL_ROUTES);
  act(() => failed.retry());

  // Assert
  expect(result.current.state).toBe("loading");
  await waitFor(() => expect(result.current.state).toBe("ready"));
});

test("a server fault without the error envelope reads as a sentence", async () => {
  fakeFetch({ ...ALL_ROUTES, "GET /api/schema": { status: 500, text: "<h1>Internal Server Error</h1>" } });

  const { result } = renderHook(() => useBootstrap());

  await waitFor(() => expect(result.current.state).toBe("error"));
  expect(result.current).toMatchObject({ state: "error", message: SERVER_FAULT_MESSAGE });
});

test("unmounting aborts the requests in flight", () => {
  const { calls } = fakeFetch(ALL_ROUTES);
  const { unmount } = renderHook(() => useBootstrap());

  unmount();

  expect(calls).toHaveLength(3);
  expect(calls.every((call) => call.init.signal?.aborted === true)).toBe(true);
});

test("the first failure aborts the sibling requests", async () => {
  const routes: FakeRoutes = { ...ALL_ROUTES };
  delete routes[META_ROUTE];
  const { calls } = fakeFetch(routes);

  const { result } = renderHook(() => useBootstrap());

  await waitFor(() => expect(result.current.state).toBe("error"));
  const siblings = calls.filter((call) => call.path !== "/api/meta");
  expect(siblings).toHaveLength(2);
  expect(siblings.every((call) => call.init.signal?.aborted === true)).toBe(true);
  expect(result.current).toMatchObject({ message: NETWORK_ERROR_MESSAGE });
});
