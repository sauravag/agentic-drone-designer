import { renderHook } from "@testing-library/react";
import { StrictMode } from "react";
import { expect, test } from "vitest";

import { useMissionScope } from "./missionScope";

test("renew aborts the current signal and hands out a fresh one", () => {
  const { result } = renderHook(() => useMissionScope());
  const first = result.current.signal();

  const second = result.current.renew();

  expect(first.aborted).toBe(true);
  expect(second.aborted).toBe(false);
  expect(result.current.signal()).toBe(second);
});

test("unmounting aborts the current signal", () => {
  const { result, unmount } = renderHook(() => useMissionScope());
  const signal = result.current.signal();

  unmount();

  expect(signal.aborted).toBe(true);
});

test("StrictMode's second mount leaves a live signal", () => {
  const { result } = renderHook(() => useMissionScope(), { wrapper: StrictMode });

  expect(result.current.signal().aborted).toBe(false);
});
