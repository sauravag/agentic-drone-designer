import { afterEach, expect, test, vi } from "vitest";

import indexHtml from "../../index.html?raw";
import { THEME_STORAGE_KEY } from "./theme";
import toggleCss from "./ThemeToggle.css?raw";
import shellCss from "../app/Shell.css?raw";

/** The classic inline script in <head> that sets the theme before the first paint. */
function inlineThemeScript(): string {
  const match = /<head>[\s\S]*?<script>([\s\S]*?)<\/script>[\s\S]*?<\/head>/.exec(indexHtml);
  if (match === null) throw new Error("index.html has no inline script in <head>");
  return match[1]!;
}

const runScript = (): void => new Function(inlineThemeScript())();

afterEach(() => {
  vi.unstubAllGlobals();
  window.localStorage.clear();
  delete document.documentElement.dataset.theme;
});

test("the inline script uses theme.ts's storage key", () => {
  expect(inlineThemeScript()).toContain(JSON.stringify(THEME_STORAGE_KEY));
});

test("the inline script applies a saved choice, else the system preference", () => {
  vi.stubGlobal("matchMedia", vi.fn(() => ({ matches: false })));
  runScript();
  expect(document.documentElement.dataset.theme).toBe("light");

  window.localStorage.setItem(THEME_STORAGE_KEY, "dark");
  runScript();
  expect(document.documentElement.dataset.theme).toBe("dark");

  window.localStorage.setItem(THEME_STORAGE_KEY, "system");
  vi.stubGlobal("matchMedia", vi.fn(() => ({ matches: true })));
  runScript();
  expect(document.documentElement.dataset.theme).toBe("dark");
});

test("the inline script survives blocked storage and a missing matchMedia", () => {
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
    throw new Error("blocked");
  });
  vi.stubGlobal("matchMedia", undefined);
  expect(runScript).not.toThrow();
  expect(document.documentElement.dataset.theme).toBe("dark");
});

test("the theme toggle's styles live beside it", () => {
  expect(toggleCss).toMatch(/\.theme-toggle\s*{/);
  expect(shellCss).not.toMatch(/\.theme-toggle/);
});
