import { act, renderHook } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import { useDocumentTheme } from "./useDocumentTheme";

afterEach(() => {
  delete document.documentElement.dataset.theme;
});

/** MutationObserver reports on a microtask; let it run inside act. */
async function setTheme(theme: string | undefined): Promise<void> {
  await act(async () => {
    if (theme === undefined) delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = theme;
    await Promise.resolve();
  });
}

test("follows data-theme changes on html", async () => {
  document.documentElement.dataset.theme = "light";
  const { result } = renderHook(() => useDocumentTheme());
  expect(result.current).toBe("light");
  await setTheme("dark");
  expect(result.current).toBe("dark");
  await setTheme("light");
  expect(result.current).toBe("light");
});

test("defaults to dark, like the tokens, when data-theme is absent or unknown", async () => {
  const { result, unmount } = renderHook(() => useDocumentTheme());
  expect(result.current).toBe("dark");
  await setTheme("sepia");
  expect(result.current).toBe("dark");
  unmount();
});
