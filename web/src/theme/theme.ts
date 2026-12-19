/**
 * Light or dark. `data-theme` on <html> is always set from here: from the system preference by default, or from an
 * explicit choice kept in localStorage. Storage is a per-viewer convenience, so every access is wrapped: in a private
 * window or with storage blocked the app still works and simply follows the system.
 */
import { useCallback, useEffect, useLayoutEffect, useState } from "react";

export type ThemeChoice = "system" | "light" | "dark";
export type Theme = "light" | "dark";

export const THEME_STORAGE_KEY = "isr-forge.theme";
const THEME_CHOICES: readonly ThemeChoice[] = ["system", "light", "dark"];
const DARK_QUERY = "(prefers-color-scheme: dark)";
/** With no matchMedia to ask, use dark: the tokens' own default. */
const PREFERS_DARK_UNKNOWN = true;

function isThemeChoice(value: unknown): value is ThemeChoice {
  return typeof value === "string" && (THEME_CHOICES as readonly string[]).includes(value);
}

export function loadThemeChoice(): ThemeChoice {
  try {
    const stored = window.localStorage.getItem(THEME_STORAGE_KEY);
    return isThemeChoice(stored) ? stored : "system";
  } catch {
    return "system"; // storage blocked or unavailable: follow the system
  }
}

export function saveThemeChoice(choice: ThemeChoice): void {
  try {
    window.localStorage.setItem(THEME_STORAGE_KEY, choice);
  } catch {
    // Ignored on purpose: the choice still applies for this visit, it just won't be remembered.
  }
}

export function resolveTheme(choice: ThemeChoice, prefersDark: boolean): Theme {
  if (choice === "system") return prefersDark ? "dark" : "light";
  return choice;
}

export function applyTheme(theme: Theme): void {
  document.documentElement.dataset.theme = theme;
}

function darkQuery(): MediaQueryList | null {
  return typeof window.matchMedia === "function" ? window.matchMedia(DARK_QUERY) : null;
}

function systemPrefersDark(): boolean {
  return darkQuery()?.matches ?? PREFERS_DARK_UNKNOWN;
}

/** For main.tsx, before React's first render: the saved or system theme is on <html> before the first paint. */
export function applyInitialTheme(): void {
  applyTheme(resolveTheme(loadThemeChoice(), systemPrefersDark()));
}

export interface ThemeControl {
  choice: ThemeChoice;
  setChoice: (choice: ThemeChoice) => void;
}

export function useTheme(): ThemeControl {
  const [choice, setChoiceState] = useState<ThemeChoice>(loadThemeChoice);
  const [prefersDark, setPrefersDark] = useState<boolean>(systemPrefersDark);

  // Track the OS setting; it only matters while "system" is chosen, which resolveTheme takes care of.
  useEffect(() => {
    const query = darkQuery();
    if (query === null) return undefined;
    const onChange = (event: { matches: boolean }): void => setPrefersDark(event.matches);
    query.addEventListener("change", onChange);
    setPrefersDark(query.matches);
    return () => query.removeEventListener("change", onChange);
  }, []);

  // Layout effect: the new colours land before the browser paints, so a change never flashes the old theme.
  useLayoutEffect(() => {
    applyTheme(resolveTheme(choice, prefersDark));
  }, [choice, prefersDark]);

  const setChoice = useCallback((next: ThemeChoice) => {
    saveThemeChoice(next);
    setChoiceState(next);
  }, []);

  return { choice, setChoice };
}
