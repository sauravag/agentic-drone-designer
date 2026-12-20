import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { TICK_MS, useElapsedSeconds } from "./useElapsed";

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

const ANCHOR = { serverS: 30, receivedAt: 0 };

test("ticks forward from the server's reading", () => {
  let clock = 0;
  const { result } = renderHook(() => useElapsedSeconds(ANCHOR, true, () => clock));
  expect(result.current).toBe(30);
  clock = 3_000;
  act(() => void vi.advanceTimersByTime(TICK_MS));
  expect(result.current).toBe(33);
});

test("the clock is right after a long gap between ticks", () => {
  let clock = 0;
  const { result } = renderHook(() => useElapsedSeconds(ANCHOR, true, () => clock));
  clock = 120_000; // a background tab ran no timers
  act(() => void document.dispatchEvent(new Event("visibilitychange")));
  expect(result.current).toBe(150);
});

test("the clock stops at the server's last reading when the run ends", () => {
  let clock = 0;
  const { result, rerender } = renderHook(({ ticking }) => useElapsedSeconds(ANCHOR, ticking, () => clock), {
    initialProps: { ticking: true },
  });
  clock = 5_000;
  act(() => void vi.advanceTimersByTime(TICK_MS));
  expect(result.current).toBe(35);
  rerender({ ticking: false });
  clock = 60_000;
  act(() => void vi.advanceTimersByTime(10 * TICK_MS));
  expect(result.current).toBe(30);
});

test("is null with no reading yet", () => {
  const { result } = renderHook(() => useElapsedSeconds(null, true, () => 0));
  expect(result.current).toBeNull();
});

test("uses performance.now by default, which fake timers drive", () => {
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval", "performance"] });
  const anchor = { serverS: 1, receivedAt: performance.now() };
  const { result } = renderHook(() => useElapsedSeconds(anchor, true));
  act(() => void vi.advanceTimersByTime(4 * TICK_MS));
  expect(result.current).toBe(5);
});

test("stops listening and ticking on unmount", () => {
  const clear = vi.spyOn(globalThis, "clearInterval");
  const { unmount } = renderHook(() => useElapsedSeconds(ANCHOR, true, () => 0));
  unmount();
  expect(clear).toHaveBeenCalled();
});
