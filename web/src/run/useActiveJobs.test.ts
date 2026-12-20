import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { NETWORK_ERROR_MESSAGE } from "../api/client";
import { fakeFetch } from "../test/fakeFetch";
import { useActiveJobs } from "./useActiveJobs";

const JOBS_ROUTE = "GET /api/jobs";
const J1 = { job_id: "j1", state: "running", run_id: "r1", mission_name: "Coastal patrol" };
const J2 = { job_id: "j2", state: "queued", run_id: null, mission_name: "" };

afterEach(() => {
  vi.unstubAllGlobals();
});

test("loads the unfinished jobs and refreshes on demand", async () => {
  let answers = [{ jobs: [J1] }, { jobs: [J1, J2] }];
  const { calls } = fakeFetch({ [JOBS_ROUTE]: () => ({ status: 200, json: answers.shift() }) });
  const { result } = renderHook(() => useActiveJobs());

  expect(result.current.isLoaded).toBe(false);
  await waitFor(() => expect(result.current.isLoaded).toBe(true));
  expect(result.current.jobs.map((job) => job.job_id)).toEqual(["j1"]);

  act(() => result.current.refresh());
  await waitFor(() => expect(result.current.jobs.map((job) => job.job_id)).toEqual(["j1", "j2"]));
  expect(calls).toHaveLength(2);
  expect(calls[0]!.init.signal?.aborted).toBe(true);
  answers = [];
});

test("a failed load keeps the rail usable with the reason", async () => {
  fakeFetch({});
  const { result } = renderHook(() => useActiveJobs());
  await waitFor(() => expect(result.current.error).toBe(NETWORK_ERROR_MESSAGE));
  expect(result.current.jobs).toEqual([]);
  expect(result.current.isLoaded).toBe(true);
});

test("a malformed row drops only itself", async () => {
  fakeFetch({ [JOBS_ROUTE]: { status: 200, json: { jobs: [J1, { job_id: 5 }] } } });
  const { result } = renderHook(() => useActiveJobs());
  await waitFor(() => expect(result.current.isLoaded).toBe(true));
  expect(result.current.jobs).toHaveLength(1);
});

test("aborts on unmount and ignores the late answer", async () => {
  const { calls } = fakeFetch({ [JOBS_ROUTE]: { status: 200, json: { jobs: [J1] } } });
  const { result, unmount } = renderHook(() => useActiveJobs());
  unmount();
  await Promise.resolve();
  expect(calls[0]!.init.signal?.aborted).toBe(true);
  expect(result.current.jobs).toEqual([]);
});

test("refresh after unmount fetches nothing", async () => {
  const { calls } = fakeFetch({ [JOBS_ROUTE]: { status: 200, json: { jobs: [] } } });
  const { result, unmount } = renderHook(() => useActiveJobs());
  unmount();
  result.current.refresh();
  expect(calls).toHaveLength(1);
});

test("a load then a failed refresh keeps the same jobs and sets the error", async () => {
  let round = 0;
  fakeFetch({ [JOBS_ROUTE]: () => (round++ === 0 ? { status: 200, json: { jobs: [J1] } } : { status: 200, text: "<html>" }) });
  const { result } = renderHook(() => useActiveJobs());
  await waitFor(() => expect(result.current.isLoaded).toBe(true));
  act(() => result.current.refresh());
  await waitFor(() => expect(result.current.error).not.toBeNull());
  expect(result.current.jobs.map((job) => job.job_id)).toEqual(["j1"]);
});
