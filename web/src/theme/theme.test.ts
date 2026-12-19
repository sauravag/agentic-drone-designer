import { act, render, renderHook, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createElement } from "react";
import { afterEach, expect, test, vi } from "vitest";

import {
  applyInitialTheme,
  applyTheme,
  loadThemeChoice,
  resolveTheme,
  saveThemeChoice,
  THEME_STORAGE_KEY,
  useTheme,
} from "./theme";
import { ThemeToggle } from "./ThemeToggle";

type Listener = (event: { matches: boolean }) => void;

/** A controllable `prefers-color-scheme: dark` query (jsdom has no matchMedia). */
function stubColorScheme(initiallyDark: boolean): { setDark: (dark: boolean) => void } {
  const listeners = new Set<Listener>();
  const query = {
    matches: initiallyDark,
    addEventListener: (_type: string, listener: Listener) => listeners.add(listener),
    removeEventListener: (_type: string, listener: Listener) => listeners.delete(listener),
  };
  vi.stubGlobal("matchMedia", vi.fn(() => query));
  return {
    setDark: (dark) => {
      query.matches = dark;
      listeners.forEach((listener) => listener({ matches: dark }));
    },
  };
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  window.localStorage.clear();
  delete document.documentElement.dataset.theme;
});

test("theme: system follows the OS, explicit choices win", () => {
  expect(resolveTheme("system", true)).toBe("dark");
  expect(resolveTheme("system", false)).toBe("light");
  expect(resolveTheme("light", true)).toBe("light");
  expect(resolveTheme("dark", false)).toBe("dark");
});

test("theme: unreadable storage falls back to system", () => {
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
    throw new Error("denied");
  });
  expect(loadThemeChoice()).toBe("system");
});

test("theme: a stored choice is read back, and anything else reads as system", () => {
  saveThemeChoice("dark");
  expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe("dark");
  expect(loadThemeChoice()).toBe("dark");

  window.localStorage.setItem(THEME_STORAGE_KEY, "sepia");
  expect(loadThemeChoice()).toBe("system");
});

test("theme: a storage failure on save is ignored", () => {
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
    throw new Error("quota");
  });
  expect(() => saveThemeChoice("light")).not.toThrow();
});

test("theme: applyTheme sets data-theme on the document", () => {
  applyTheme("light");
  expect(document.documentElement.dataset.theme).toBe("light");
});

test("theme: while system is chosen, the page follows the OS setting as it changes", () => {
  const scheme = stubColorScheme(true);
  const { result } = renderHook(() => useTheme());
  expect(result.current.choice).toBe("system");
  expect(document.documentElement.dataset.theme).toBe("dark");

  act(() => scheme.setDark(false));
  expect(document.documentElement.dataset.theme).toBe("light");

  // An explicit choice wins over later OS changes, and is saved.
  act(() => result.current.setChoice("dark"));
  act(() => scheme.setDark(false));
  expect(document.documentElement.dataset.theme).toBe("dark");
  expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe("dark");
});

test("theme toggle cycles and sets data-theme", async () => {
  stubColorScheme(true);
  const user = userEvent.setup();
  render(createElement(ThemeToggle));

  await user.click(screen.getByRole("button", { name: "Theme: System" }));
  expect(screen.getByRole("button", { name: "Theme: Light" })).toBeInTheDocument();
  expect(document.documentElement.dataset.theme).toBe("light");

  await user.click(screen.getByRole("button", { name: "Theme: Light" }));
  expect(document.documentElement.dataset.theme).toBe("dark");

  await user.click(screen.getByRole("button", { name: "Theme: Dark" }));
  expect(screen.getByRole("button", { name: "Theme: System" })).toBeInTheDocument();
  expect(document.documentElement.dataset.theme).toBe("dark"); // the OS prefers dark
});

test("theme toggle works with no storage and no matchMedia at all", async () => {
  vi.stubGlobal("matchMedia", undefined);
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
    throw new Error("denied");
  });
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
    throw new Error("denied");
  });
  const user = userEvent.setup();
  render(createElement(ThemeToggle));

  await user.click(screen.getByRole("button", { name: "Theme: System" }));

  expect(document.documentElement.dataset.theme).toBe("light");
});

test("theme: applyInitialTheme sets data-theme before React renders, from storage or the OS", () => {
  stubColorScheme(false);
  applyInitialTheme();
  expect(document.documentElement.dataset.theme).toBe("light");

  window.localStorage.setItem(THEME_STORAGE_KEY, "dark");
  applyInitialTheme();
  expect(document.documentElement.dataset.theme).toBe("dark");
});
