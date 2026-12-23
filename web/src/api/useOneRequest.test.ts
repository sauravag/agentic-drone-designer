import { act, renderHook } from "@testing-library/react";
import { StrictMode } from "react";
import { expect, test, vi } from "vitest";

import { ApiRequestError } from "./client";
import { useOneRequest } from "./useOneRequest";

/** A request the test answers itself. */
function held() {
  let resolve: (value: string) => void = () => undefined;
  let reject: (error: unknown) => void = () => undefined;
  const promise = new Promise<string>((yes, no) => { resolve = yes; reject = no; });
  const send = vi.fn((_signal: AbortSignal) => promise);
  return { send, resolve: (v: string) => { resolve(v); }, reject: (e: unknown) => { reject(e); } };
}

const setUp = () => renderHook(() => useOneRequest(), { wrapper: StrictMode });

test("one request at a time: a second is refused until the first ends", async () => {
  const { result } = setUp();
  const [first, second] = [held(), held()];
  const onDone = vi.fn();
  act(() => { result.current.run(first.send, onDone); });
  act(() => { result.current.run(second.send, onDone); });
  expect(result.current.pending).toBe(true);
  expect(second.send).not.toHaveBeenCalled();

  await act(async () => { first.resolve("one"); });
  expect(onDone.mock.calls).toEqual([["one"]]);
  expect(result.current.pending).toBe(false);
  act(() => { result.current.run(second.send, onDone); });
  expect(second.send).toHaveBeenCalledTimes(1);
});

test("a failure is kept, with its details, until the next request starts", async () => {
  const { result } = setUp();
  const [first, second] = [held(), held()];
  act(() => { result.current.run(first.send, vi.fn()); });
  await act(async () => { first.reject(new ApiRequestError(422, "invalid", "Fix this.", ["A: bad", "B: worse"])); });
  expect(result.current).toMatchObject({ pending: false,
    failure: { message: "Fix this.", details: ["A: bad", "B: worse"] } });
  act(() => { result.current.run(second.send, vi.fn()); });
  expect(result.current.failure).toBeNull();
});

test("unmounting aborts the request and drops its answer", async () => {
  const { result, unmount } = setUp();
  const request = held();
  const onDone = vi.fn();
  act(() => { result.current.run(request.send, onDone); });
  unmount();
  expect(request.send.mock.calls[0]?.[0].aborted).toBe(true);
  await act(async () => { request.resolve("late"); });
  expect(onDone).not.toHaveBeenCalled();
});

test("a request reports its failure to the one who asked, as well as keeping it", async () => {
  const { result } = setUp();
  const request = held();
  const onFailed = vi.fn();
  act(() => { result.current.run(request.send, vi.fn(), { onFailed }); });
  await act(async () => { request.reject(new ApiRequestError(409, "busy", "Busy.")); });
  expect(onFailed.mock.calls).toEqual([[{ message: "Busy.", details: [] }]]);
});

test("cancelling frees the next request at once and drops the old answer, saying when it is settled", async () => {
  const { result } = setUp();
  const [first, second] = [held(), held()];
  const [onDone, onCancelled] = [vi.fn(), vi.fn()];
  act(() => { result.current.run(first.send, onDone, { onCancelled }); });
  act(() => { result.current.cancel(); });
  expect(first.send.mock.calls[0]?.[0].aborted).toBe(true);
  expect(result.current).toMatchObject({ pending: false, failure: null });
  act(() => { result.current.run(second.send, onDone); });
  expect(onCancelled).not.toHaveBeenCalled(); // the server may still be reading it
  await act(async () => { first.resolve("late"); });
  expect(onCancelled).toHaveBeenCalledOnce();
  expect(onDone).not.toHaveBeenCalled();
  expect(result.current.pending).toBe(true); // the second is not ended by the first's late answer
});

test("a request cut off by leaving still says when it is settled, by an answer or by the abort", async () => {
  for (const settle of ["resolve", "reject"] as const) {
    const { result, unmount } = setUp();
    const request = held();
    const [onCancelled, onFailed] = [vi.fn(), vi.fn()];
    act(() => { result.current.run(request.send, vi.fn(), { onCancelled, onFailed }); });
    unmount();
    await act(async () => { request[settle]("late"); });
    expect(onCancelled).toHaveBeenCalledOnce();
    expect(onFailed).not.toHaveBeenCalled();
  }
});
